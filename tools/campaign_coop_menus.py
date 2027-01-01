import sys,os,re,time,json,subprocess,traceback
from pathlib import Path
root=Path(os.environ.get('GTA_TOOLKIT_WORKSPACE', str(Path(__file__).resolve().parents[2]))); game=Path(os.environ.get('GTA_TOOLKIT_COOP_GAME_DIR', str(root/'test_game_x64_v050')))
injector=Path(os.environ.get('GTA_TOOLKIT_COOP_INJECTOR', str(root/'repos'/'sa_coop'/'dist'/'SA-COOP'/'SA-COOP-x64.exe')))
coop_dll=Path(os.environ.get('GTA_TOOLKIT_COOP_TEST_DLL', str(game/'coop64_test.dll'))); out=Path(sys.argv[1]) if len(sys.argv)>1 else Path(os.environ.get('GTA_TOOLKIT_RUNTIME', str(root/'gta_toolkit'/'runtime')))/'coop_menus.json'
sa_ini=Path(os.environ.get('GTA_TOOLKIT_SA_INI', str(root/'ud_v050_host'/'GTA San Andreas User Files'/'sa.ini')))
sa_bak=None
if sa_ini.exists():
 sa_bak=sa_ini.read_text(encoding='utf-8'); tt=sa_bak
 for k,v in [('Resolution','Resolution=800x600x32'),('WindowMode','WindowMode=windowed'),('SkipDeviceWindow','SkipDeviceWindow=1'),('SkipIntro','SkipIntro=1'),('RendererNote','RendererNote='),('RendererStarting','RendererStarting='),('CrashReportShown','CrashReportShown='),('MenuStyle','MenuStyle=0')]: tt=re.sub(rf'(?m)^{k}=.*$',v,tt)
 sa_ini.write_text(tt,encoding='utf-8')
coop_ini=game/'coop'/'coop.ini'; coop_bak=coop_ini.read_text(encoding='utf-8',errors='ignore')
testdir=game/'coop'/'test'; cmd=testdir/'cmd.txt'; resp=testdir/'res.txt'
res={'lane':'coop_menus_tb','ok':False,'steps':{}}
import ctypes
from ctypes import wintypes
_u=ctypes.windll.user32
def accept_device_dialog():
    found=[]
    WNDENUMPROC=ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
    def cb(h,l):
        n=_u.GetWindowTextLengthW(h)
        if n>0:
            b=ctypes.create_unicode_buffer(n+1); _u.GetWindowTextW(h,b,n+1)
            if 'device selection' in b.value.lower(): found.append(h)
        return True
    _u.EnumWindows(WNDENUMPROC(cb),0)
    for h in found:
        _u.PostMessageW(h,0x0111,1,0); _u.PostMessageW(h,0x0100,0x0D,0); _u.PostMessageW(h,0x0101,0x0D,0)
    return bool(found)

def find_pids():
 r=subprocess.run(['powershell','-NoProfile','-Command',"Get-CimInstance Win32_Process -Filter \"Name='gta_sa.exe'\" | Where-Object {$_.ExecutablePath -like '*test_game_x64_v050*'} | Select-Object -ExpandProperty ProcessId"],capture_output=True,text=True,timeout=10)
 return {int(x) for x in r.stdout.split() if x.strip().isdigit()}
def kill_all():
 for p in find_pids():
  subprocess.run(['taskkill','/F','/T','/PID',str(p)],capture_output=True,timeout=10)
def tb(command, timeout=8.0):
 try: resp.unlink()
 except FileNotFoundError: pass
 tmp=cmd.with_suffix('.tmp'); tmp.write_text(command,encoding='utf-8'); os.replace(tmp,cmd)
 dl=time.time()+timeout
 while time.time()<dl:
  if resp.exists():
   try:
    txt=resp.read_text(encoding='utf-8')
    if txt.strip(): return json.loads(txt)
   except Exception: pass
  time.sleep(.05)
 return {'ok':False,'error':'testbot timeout'}
def D(x): return x.get('data',{}) if isinstance(x,dict) else {}
proc=None; logf=None
try:
 t=re.sub(r'(?m)^auto_connect\s*=.*$','auto_connect = 0',coop_bak)
 t=re.sub(r'(?m)^mode\s*=.*$','mode = host',t)
 coop_ini.write_text(t,encoding='utf-8')
 for f in [cmd,resp]:
  try: f.unlink()
  except FileNotFoundError: pass
 env=dict(os.environ); env['GTA_TOOLKIT_PORT']='56620'; env['GTASA_RENDERER']='opengl'; env['GTASA_PORT_NO_MESSAGE_BOX']='1'
 logf=open(testdir/'launcher.log','w',encoding='utf-8')
 proc=subprocess.Popen([str(injector),'--dll',str(coop_dll),str(game/'gta_sa.exe')],cwd=str(game),env=env,stdout=logf,stderr=subprocess.STDOUT)
 # wait for testbot ping
 dl=time.time()+25; ping=None
 while time.time()<dl:
  accept_device_dialog()
  ping=tb('ping',timeout=1.5)
  if ping.get('pong'): break
  time.sleep(.3)
 res['steps']['ping']=ping
 if not ping.get('pong'): raise RuntimeError('testbot did not answer ping')
 # frontend connect menu tests
 res['steps']['connect_show']=tb('connect_menu 1'); time.sleep(.2)
 res['steps']['state_connect']=tb('state')
 res['steps']['connect_tab1']=tb('connect_tab tab=1'); time.sleep(.15)
 res['steps']['state_host']=tb('state')
 res['steps']['connect_tab0']=tb('connect_tab tab=0'); time.sleep(.15)
 res['steps']['state_join']=tb('state')
 res['steps']['connect_games']=tb('connect_open_games'); time.sleep(.2)
 res['steps']['state_games']=tb('state')
 res['steps']['connect_hide']=tb('connect_menu 0')
 # start new game via TestBot
 res['steps']['new_game']=tb('new_game')
 dl=time.time()+30; st=None
 while time.time()<dl:
  st=tb('state')
  if D(st).get('player_ready') and D(st).get('in_game'): break
  time.sleep(.4)
 res['steps']['state_game']=st
 if not (D(st).get('player_ready') and D(st).get('in_game')): raise RuntimeError('player not ready after new_game')
 res['steps']['players_show']=tb('players_menu 1'); time.sleep(.2)
 res['steps']['state_players']=tb('state')
 res['steps']['players_gift']=tb('players_gift to=1 amount=100'); time.sleep(.15)
 res['steps']['players_voice']=tb('players_voice to=1 pct=75'); time.sleep(.15)
 res['steps']['state_players2']=tb('state')
 res['steps']['players_hide']=tb('players_menu 0')
 res['steps']['anims_open']=tb('anims_menu emote=1'); time.sleep(.15)
 res['steps']['state_anims']=tb('state')
 res['steps']['anims_close']=tb('anims_close')
 res['steps']['skins_open']=tb('skins_menu item=0'); time.sleep(.15)
 res['steps']['state_skins']=tb('state')
 res['steps']['skins_close']=tb('skins_menu item=-')
 res['steps']['chat_open']=tb('chat_open'); time.sleep(.15)
 res['steps']['state_chat']=tb('state')
 res['steps']['chat_close']=tb('chat_close')
 checks={
  'connect_menu_visible': bool(D(res['steps']['state_connect']).get('connect_menu')),
  'connect_initial_tab_visible': D(res['steps']['state_connect']).get('connect_page') in (0,1),
  'connect_tab_host': D(res['steps']['state_host']).get('connect_page')==1,
  'connect_tab_join': D(res['steps']['state_join']).get('connect_page')==0,
  'connect_open_games': D(res['steps']['state_games']).get('connect_page')==3,
  'players_menu_visible': bool(D(res['steps']['state_players']).get('players_menu')),
  'players_gift_selected': D(res['steps']['state_players2']).get('players_gift_to')==1,
  'anims_menu_visible': bool(D(res['steps']['state_anims']).get('anims_menu')),
  'skins_menu_visible': bool(D(res['steps']['state_skins']).get('skins_menu')),
  'chat_open': bool(D(res['steps']['state_chat']).get('chat_open')),
  'chat_closed': not bool(D(tb('state')).get('chat_open')),
 }
 res['notes']={'players_voice_for': D(res['steps']['state_players2']).get('players_voice_for'),
               'voice_requires_connected_peer': True}
 res['checks']=checks; res['ok']=all(checks.values())
except Exception as e:
 res['error']=repr(e); res['traceback']=traceback.format_exc()
finally:
 if logf:
  try: logf.close()
  except Exception: pass
 if proc and proc.poll() is None:
  try: subprocess.run(['taskkill','/F','/T','/PID',str(proc.pid)],capture_output=True,timeout=10)
  except Exception: pass
 kill_all()
 try: coop_ini.write_text(coop_bak,encoding='utf-8')
 except Exception: pass
 try:
  if sa_bak is not None: sa_ini.write_text(sa_bak,encoding='utf-8')
 except Exception: pass
 subprocess.run(['powershell','-NoProfile','-Command',"Get-CimInstance Win32_Process -Filter \"Name='coop-server.exe'\" | Where-Object {$_.ExecutablePath -like '*test_game_x64_v050*'} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],capture_output=True,timeout=10)
 time.sleep(.3)
 out.write_text(json.dumps(res,ensure_ascii=False,indent=1),encoding='utf-8')
 print(json.dumps(res.get('checks',res),ensure_ascii=False),flush=True)
 sys.exit(0 if res.get('ok') else 1)
