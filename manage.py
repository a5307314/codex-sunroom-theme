"""Install the local candidate without modifying Codex, its config or the original entry."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import msvcrt
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parent
STATE = '.sunroom-install.json'
SHORTCUT = '晴空之室 · 本地候选.lnk'


def digest(raw):
    return None if raw is None else hashlib.sha256(raw).hexdigest()


def reparse(path):
    try:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except FileNotFoundError:
        return False


def read(path):
    if reparse(path):
        raise ValueError(f'重解析点需要先处理：{path.name}')
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def pack(data):
    return (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + '\n').encode('utf8')


def replace(path, prior, data):
    if read(path) != prior:
        raise ValueError(f'文件已变化：{path.name}')
    if data is None:
        path.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        if read(path) != prior:
            raise ValueError(f'文件已变化：{path.name}')
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def apply(changes, write=replace):
    completed = []
    try:
        for path, prior, data in changes:
            if prior == data:
                continue
            write(path, prior, data)
            completed.append((path, prior, data))
    except BaseException as error:
        failures = []
        for path, prior, data in reversed(completed):
            try:
                replace(path, data, prior)
            except (ValueError, OSError):
                failures.append(path.name)
        if failures:
            raise RuntimeError('需要手动复核的文件：' + '、'.join(failures)) from error
        raise


def names(files):
    if not isinstance(files, dict) or not files:
        raise ValueError('无运行清单')
    if len({name.casefold() for name in files}) != len(files):
        raise ValueError('运行清单包含同名项')
    for name, checksum in files.items():
        supported = re.fullmatch(r'[a-z][a-z0-9_-]*\.(?:py|js|css|svg|png|webp|txt|ttf|woff2)', name)
        if not (supported or name in {'LICENSE', 'sunroom-fontpack.json'}) or not re.fullmatch(r'[a-f0-9]{64}', checksum):
            raise ValueError('无效运行清单项目')
    return files


def powershell(script, **settings):
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    encoding = "[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false);$ErrorActionPreference='Stop';"
    return subprocess.check_output([str(shell), '-NoProfile', '-NonInteractive', '-Command', encoding + script],
                                   env={**os.environ, **settings}, encoding='utf8', timeout=25,
                                   creationflags=subprocess.CREATE_NO_WINDOW).strip()


def shortcut_bytes(folder):
    pythonw = Path(sys.executable).with_name('pythonw.exe')
    if not pythonw.is_file():
        raise FileNotFoundError('找不到同版本 pythonw.exe')
    script = r"""
    $ws=New-Object -ComObject WScript.Shell
    $s=$ws.CreateShortcut($env:SUN08_LNK)
    $s.TargetPath=$env:SUN08_PY
    $s.Arguments='-I -B "'+$env:SUN08_BOOT+'"'
    $s.WorkingDirectory=$env:SUN08_DIR
    $s.Description='Sunroom for Codex - local candidate'
    $s.Save()
    $v=$ws.CreateShortcut($env:SUN08_LNK)
    if($v.TargetPath -ne $s.TargetPath -or $v.Arguments -ne $s.Arguments -or $v.WorkingDirectory -ne $s.WorkingDirectory){throw 'shortcut verification failed'}
    """
    with tempfile.TemporaryDirectory(prefix='sunroom-shortcut-') as temp:
        path = Path(temp) / 'sunroom.lnk'
        powershell(script, SUN08_LNK=str(path), SUN08_PY=str(pythonw),
                   SUN08_BOOT=str(folder / 'start.py'), SUN08_DIR=str(folder))
        return path.read_bytes()


class Installation:
    def __init__(self, folder, desktop, source=BASE):
        self.folder = folder
        self.link = desktop / SHORTCUT
        self.state_path = folder / STATE
        self.source = source

    @contextmanager
    def locked(self):
        if reparse(self.folder) or not self.link.parent.is_dir():
            raise ValueError('安装位置或桌面无效')
        self.folder.mkdir(exist_ok=True)
        lock = self.folder / '.sunroom-install.lock'
        if reparse(lock):
            raise ValueError('安装锁无效')
        with lock.open('a+b') as handle:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            yield

    def state(self):
        raw = read(self.state_path)
        state = json.loads(raw) if raw is not None else None
        if raw is not None:
            if not isinstance(state, dict) or state.get('format') != 1:
                raise ValueError('无法识别安装标记')
            for name, expected in names(state['files']).items():
                if digest(read(self.folder / name)) != expected:
                    raise ValueError(f'已安装文件发生变化：{name}')
        link = read(self.link)
        if link is not None and (not state or state['link'] != digest(link)):
            raise ValueError('候选快捷方式已存在且来源未知')
        return raw, state, link

    def install(self, write=replace):
        meta = json.loads((self.source / 'runtime.json').read_bytes())
        files = names(meta['files'])
        payload = {name: read(self.source / name) for name in files}
        if any(digest(payload[name]) != expected for name, expected in files.items()):
            raise ValueError('候选文件与清单不符')
        with self.locked():
            raw, old, link = self.state()
            previous = old['files'] if old else {}
            changes = []
            for name in sorted(previous.keys() | files.keys()):
                path = self.folder / name
                current = read(path)
                if current is not None and name not in previous:
                    raise ValueError(f'同名文件来源未知：{name}')
                changes.append((path, current, payload.get(name)))
            new_link = link if link else shortcut_bytes(self.folder)
            identifier = old['backup'] if old else None
            if old and (old['version'] != meta['version'] or previous != files):
                identifier = '.rollback-' + secrets.token_hex(8)
                backup = self.folder / identifier
                backup.mkdir()
                (backup / STATE).write_bytes(raw)
                for path, prior, _ in changes:
                    if prior is not None:
                        (backup / path.name).write_bytes(prior)
            state = pack(dict(format=1, version=meta['version'], files=files, link=digest(new_link), backup=identifier))
            apply(changes + [(self.state_path, raw, state), (self.link, link, new_link)], write)

    def rollback(self, write=replace):
        with self.locked():
            raw, current, link = self.state()
            identifier = current.get('backup') if current else None
            if not identifier or not re.fullmatch(r'\.rollback-[0-9a-f]{16}', identifier):
                raise ValueError('没有上一版可回退')
            backup = self.folder / identifier
            if reparse(backup):
                raise ValueError('回退目录无效')
            original = json.loads(read(backup / STATE))
            previous = names(original['files'])
            changes = []
            for name in sorted(previous.keys() | current['files'].keys()):
                path = self.folder / name
                before = read(path)
                restored = read(backup / name) if name in previous else None
                if name not in current['files'] and before is not None:
                    raise ValueError(f'同名文件来源未知：{name}')
                if digest(restored) != previous.get(name):
                    raise ValueError(f'回退文件已变化：{name}')
                changes.append((path, before, restored))
            old_state = pack({**original, 'link': digest(link) if link else current['link']})
            apply(changes + [(self.state_path, raw, old_state)], write)

    def remove(self, uninstall=False):
        with self.locked():
            raw, current, link = self.state()
            changes = [(self.link, link, None)]
            if uninstall and current:
                changes += [(self.folder / n, read(self.folder / n), None) for n in current['files']]
                changes.append((self.state_path, raw, None))
            apply(changes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'install', 'rollback', 'remove-shortcut', 'uninstall'))
    action = parser.parse_args().action
    if sys.platform != 'win32' or sys.version_info < (3, 11):
        parser.error('需要 Windows 和 Python 3.11 或更新版本')
    if action in ('check', 'install'):
        from launch import client
        spec = client()
        if not Path(sys.executable).with_name('pythonw.exe').is_file():
            parser.error('找不到同版本 pythonw.exe')
        print('已识别微软商店 Codex。相关进程数', spec['running'])
        if action == 'check':
            return
    folder = Path(os.environ['LOCALAPPDATA']) / 'SunroomCandidate'
    desktop = Path(powershell("[Environment]::GetFolderPath('DesktopDirectory')"))
    setup = Installation(folder, desktop)
    if action in ('install', 'rollback'):
        getattr(setup, action)()
    else:
        setup.remove(uninstall=action == 'uninstall')
    print('完成', action)


if __name__ == '__main__':
    main()
