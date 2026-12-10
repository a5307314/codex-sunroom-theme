"""User-launched, per-process theme. No TCP listener, persistent debugger or copy of Codex."""
import queue,ctypes,os,sys,subprocess,time,json,winreg,datetime
from pathlib import Path
from engine import Rooms, Pipes, here
K=ctypes.WinDLL('kernel32',use_last_error=True)
K.CreateMutexW.restype=K.OpenEventW.restype=ctypes.c_void_p
K.CloseHandle.argtypes=K.SetEvent.argtypes=[ctypes.c_void_p]
def notice(msg,mode=64):
 return ctypes.windll.user32.MessageBoxW(None,msg,'晴空之室 · Codex',mode|0x10000)
def log(text):
 try:(here/'state.txt').write_text(datetime.datetime.now().isoformat(timespec='seconds')+' '+text,encoding='utf8')
 except OSError:pass
def client():
 script=r"""
$ErrorActionPreference='Stop'
$env:PSModulePath="$PSHOME\Modules;"+$env:PSModulePath
$p=Get-AppxPackage -Name OpenAI.Codex
if($p.SignatureKind -ne 'Store' -or $p.PackageFamilyName -ne 'OpenAI.Codex_2p2nqsd0c76g0'){throw 'package'}
$x=Join-Path $p.InstallLocation 'app\ChatGPT.exe'
if(!(Test-Path -LiteralPath $x)){throw 'executable'}
$running=@(Get-Process -Name ChatGPT -ErrorAction SilentlyContinue | Where-Object {$_.Path -like '*\WindowsApps\OpenAI.Codex_*__2p2nqsd0c76g0\app\ChatGPT.exe'}).Count
[Console]::OutputEncoding=New-Object System.Text.UTF8Encoding($false)
[pscustomobject]@{exe=$x;running=$running}|ConvertTo-Json -Compress
"""
 shell=Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
 return json.loads(subprocess.check_output([str(shell),'-NonInteractive','-NoProfile','-Command',script],creationflags=subprocess.CREATE_NO_WINDOW,timeout=18).decode('utf-8-sig'))
def legacy():
 return Path(os.environ['LOCALAPPDATA'])/'CloudWindowCodex'/'Cloud.exe'
def auto():
 try:
  with winreg.OpenKey(winreg.HKEY_CURRENT_USER,r'Software\Microsoft\Windows\CurrentVersion\Run') as key:
   return winreg.QueryValueEx(key,'CloudWindowCodex')[0]=='"'+str(legacy())+'"'
 except OSError:return False
def suspend():
 h=K.OpenEventW(2,False,r'Local\CloudWindowCodexV1')
 if not h:return False
 try:return bool(K.SetEvent(h))
 finally:K.CloseHandle(h)
STARTUP_REPLY_SECONDS=30
PROBE_READY_SECONDS=60

class StartupError(Exception):
 pass

def initial_targets(p):
 try:
  return p.call('Target.getTargets',timeout=STARTUP_REPLY_SECONDS)['targetInfos']
 except (queue.Empty,EOFError,OSError) as err:
  code=p.proc.poll()
  if code is not None:
   detail=f'Codex 启动进程已退出（退出码 {code}）'
  elif isinstance(err,queue.Empty):
   detail=f'等待 {STARTUP_REPLY_SECONDS} 秒仍未收到回复，启动进程仍在运行'
  else:
   detail='启动通信管道已断开或读写失败'
  raise StartupError('获取窗口列表（Target.getTargets）失败：'+detail) from None

def theme(exe,probe=False):
 p=Pipes(exe,isolated=probe)
 stopped=False
 renderer=None
 try:
  last='';loaded=False;reason='closed';results=[]
  first_targets=initial_targets(p)
  p.reply_timeout=STARTUP_REPLY_SECONDS
  if probe:p.reply_deadline=time.monotonic()+PROBE_READY_SECONDS
  renderer=Rooms(p)
  if not probe:renderer.start_chats()
  while p.proc.poll() is None:
   try:
    targets,first_targets=first_targets,None
    results=renderer.tick(targets)
    active=any(isinstance(r,dict) and r.get('active') and r.get('painted') for r in results)
    ready=any(isinstance(r,dict) and r.get('css') for r in results)
    loaded |= ready or active
    if loaded:p.reply_timeout=p.DEFAULT_REPLY_SECONDS
    if ready and not probe and not stopped:stopped=suspend()
    state='active' if active else 'theme-ready' if ready else 'away' if loaded else 'waiting'
    if active:
     page=next(r for r in results if isinstance(r,dict) and r.get('active') and r.get('painted'))
     slot=page.get('settingsSlot')
     if slot not in ('sidebar','compact','appearance'):slot='none'
     known={'attach','copy','new-chat','search','send','settings','sidebar','stop','home','library','scheduled','filter','folder','folder-open','more','share','panel','like','listen','mic','voice','select','permissions','reasoning','dislike','space','plugins','branches','orbit','outline','back','forward','activity'}
     kinds=sorted(known.intersection(page.get('iconKinds',[])))
     state+=f" settings={slot} composer={int(bool(page.get('composerStyled')))} editor={int(bool(page.get('editorReady')))} icons={','.join(kinds) or 'none'}"
    if state!=last:log(('test ' if probe else '')+state);last=state
    if ready and probe:
     print('blank profile theme ready',results,'port file:',(p.profile/'DevToolsActivePort').exists(),flush=True);return
   except (ValueError,RuntimeError,KeyError):
    renderer.seen.clear()
   except (BrokenPipeError,EOFError,OSError,queue.Empty) as err:
    if isinstance(err,queue.Empty) and (probe or not loaded):
     raise StartupError(f'已收到窗口列表，主题初始化超时：{err}') from None
    if probe:
     break
    reason='closed pipe' if loaded else 'closed before ready'
    if isinstance(err,queue.Empty) and p.proc.poll() is None:
     time.sleep(.7)
     continue
    break
   if probe and time.monotonic()>=p.reply_deadline:
    raise StartupError('已收到窗口列表，但在后续等待期间主题未就绪')
   editing=any(isinstance(r,dict) and r.get('editing') for r in results)
   time.sleep(.25 if editing or renderer.chat_relay and renderer.values['whisperMode']!='off' else .7 if probe or last=='waiting' else 1.2)
  if not loaded:
   code=p.proc.poll()
   detail='通信管道已关闭' if code is None else f'启动进程退出码 {code}'
   raise StartupError('已收到窗口列表，但主题就绪前连接结束：'+detail)
  if probe:raise RuntimeError('Unexpected exit')
 finally:
  if renderer:renderer.close_chats()
  try:
   if probe:p.endtest()
   elif loaded and p.proc.poll() is None:p.proc.wait()
  finally:p.close()
  if not probe:
   if stopped and auto() and legacy().is_file():
    try:subprocess.Popen([str(legacy())],cwd=legacy().parent,creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:reason='closed legacy unavailable'
   log(reason)
def main():
 if '--check' in sys.argv:
  spec=client();print('verified package',spec['exe'],'existing processes',spec['running'],flush=True)
  theme(spec['exe'],True);return
 lock=K.CreateMutexW(None,False,r'Local\SunroomEmbeddedV2')
 if not lock:raise OSError()
 if ctypes.get_last_error()==183:
  os.startfile(r'shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!App');return
 spec=client()
 while spec['running']:
  if notice('当前 Codex 仍在运行。请先保存工作并从系统托盘完全退出 Codex，然后点“重试”。\n\n取消会保留当前窗口，不会强制结束任何任务。',0x35)!=4:return
  spec=client()
 theme(spec['exe'])
def run():
 try:main()
 except StartupError as e:
  log(str(e))
  if '--check' in sys.argv:raise SystemExit(str(e)) from None
  notice(str(e)+'。可用原图标打开 Codex。',48)
 except Exception as e:
  log('error '+type(e).__name__)
  if '--check' in sys.argv:raise
  notice('主题未能启动。请用原图标打开 Codex。\n错误类型：'+type(e).__name__,48)


if __name__=='__main__':run()
