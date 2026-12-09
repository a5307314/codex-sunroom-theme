"""Test real shortcut creation and failure recovery in a disposable installation."""
import json
from pathlib import Path
import shutil
import sys
import tempfile

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import fontprefs
from manage import Installation, SHORTCUT, digest, pack, replace


def rejected(fn):
    try:
        fn()
    except (ValueError, OSError):
        return
    raise AssertionError('Unsafe operation succeeded')


def main():
    with tempfile.TemporaryDirectory(prefix='sunroom-install-') as temp:
        root = Path(temp)
        desktop, folder, old = (root / n for n in ('桌面 两个字', '独立安装 位置', '上一版 源码'))
        for path in (desktop, folder, old):
            path.mkdir()
        shortcut = desktop / SHORTCUT
        current = json.loads((SOURCE / 'runtime.json').read_bytes())
        prior = {**current, 'version':'test-predecessor', 'files':dict(current['files'])}
        for name in current['files']:
            shutil.copyfile(SOURCE / name, old / name)
        (old / 'room.css').write_bytes((old / 'room.css').read_bytes() + b'\n/* predecessor fixture */\n')
        prior['files']['room.css'] = digest((old / 'room.css').read_bytes())
        additions = (*sorted(name for name in current['files'] if name.startswith('sunroom-')),
                     'cloud-supplement-ofl.txt', 'LICENSE')
        for name in additions:
            del prior['files'][name]
        (old / 'runtime.json').write_bytes(pack(prior))
        install = Installation(folder, desktop)
        previous = Installation(folder, desktop, old)
        prefs = folder / 'fonts.v1.json'
        shortcut.write_bytes(b'unrelated shortcut')
        rejected(previous.install)
        assert shortcut.read_bytes() == b'unrelated shortcut'
        shortcut.unlink()
        (folder / 'room.css').write_bytes(b'unrelated file')
        rejected(previous.install)
        assert (folder / 'room.css').read_bytes() == b'unrelated file'
        (folder / 'room.css').unlink()
        prefs.write_bytes(b'{damaged}')
        assert fontprefs.read(prefs) == (fontprefs.DEFAULT, True)
        previous.install()
        old_css = (folder / 'room.css').read_bytes()
        old_shortcut = shortcut.read_bytes()
        assert prefs.read_bytes() == b'{damaged}' and len(old_shortcut)>64
        legacy = dict(version=1,ui='',body='',code='',size=18,leading=1.7)
        prefs.write_bytes(pack(legacy))
        restored_prefs, warning = fontprefs.read(prefs)
        assert not warning and restored_prefs == {**fontprefs.DEFAULT, **legacy}
        chosen_art = folder / 'local-art.png'
        chosen_art.write_bytes((SOURCE/'placeholder.png').read_bytes())
        art_digest = digest(chosen_art.read_bytes())
        original = prefs.read_bytes()
        blocked = folder / 'sunroom-cloud-round.ttf'
        blocked.write_bytes(b'unmanaged')
        rejected(install.install)
        assert blocked.read_bytes() == b'unmanaged'
        blocked.unlink()

        def interrupted(limit):
            count = 0
            def write(*args):
                nonlocal count
                count += 1
                if count == limit:
                    raise OSError('synthetic failure before write')
                replace(*args)
            return write

        for boundary in range(1, 4):
            rejected(lambda: install.install(interrupted(boundary)))
            assert not blocked.exists() and (folder / 'room.css').read_bytes() == old_css
            assert shortcut.read_bytes() == old_shortcut and prefs.read_bytes() == original
        install.install()
        install.install()
        assert all(digest((folder / n).read_bytes()) == h for n, h in current['files'].items())
        assert prefs.read_bytes() == original
        for boundary in range(1, 4):
            rejected(lambda: install.rollback(interrupted(boundary)))
            assert all(digest((folder / n).read_bytes()) == h for n, h in current['files'].items())
        install.rollback()
        assert not any((folder / name).exists() for name in additions)
        assert (folder / 'room.css').read_bytes() == old_css
        install.remove()
        assert not shortcut.exists() and prefs.read_bytes() == original
        previous.install()
        install.remove(uninstall=True)
        assert not shortcut.exists() and prefs.read_bytes() == original
        assert not any((folder / n).exists() for n in prior['files'])
        assert digest(chosen_art.read_bytes()) == art_digest
        print('PASS first install, real shortcut, repeat, upgrade, 6 induced failures, rollback, removal, legacy preference and local art retention')


if __name__ == '__main__':
    main()
