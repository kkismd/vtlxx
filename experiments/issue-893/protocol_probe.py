import os, sys
from pathlib import Path
import portable_probe as p
root=Path('.tmp/issue-893/tree probe 日本語').resolve()
fake=root/'偽 agent.py'
fake.write_text('''import json,os,sys\nmode=os.environ["MODE"]\nmarker="VTLXX_NES_CHECK_COMPLETE"\nlog={"event":"lua_log","error_count":int(mode=="lua-error"),"text":{"missing-marker":"", "duplicate-marker":marker+"\\n"+marker}.get(mode,marker)}\nsummary={"event":"summary","ok":mode!="timeout","reason":"timeout" if mode=="timeout" else "frame_limit","frames_executed":0 if mode=="short" else 1}\nif mode=="bad-json": print("{")\nelif mode!="empty":\n print(json.dumps(log))\n if mode!="missing-summary": print(json.dumps(summary))\n if mode=="duplicate-summary": print(json.dumps(summary))\nsys.exit(7 if mode=="nonzero" else 0)\n''',encoding='utf8')
for mode,expected in [('ok',None),('bad-json','protocol'),('empty','protocol'),('missing-summary','protocol'),('duplicate-summary','protocol'),('missing-marker','protocol'),('duplicate-marker','protocol'),('short','protocol'),('nonzero','protocol'),('lua-error','verification'),('timeout','internal_timeout')]:
 os.environ['MODE']=mode
 try:
  p.nes_runner.run([sys.executable,str(fake)],root/'rom',root/'lua',1,marker='VTLXX_NES_CHECK_COMPLETE')
  assert expected is None,mode
 except p.nes_runner.RunFailure as e:
  assert e.kind==expected,(mode,e)
 print(mode,expected or 'ok')
try:
 p.nes_runner.run(root/'missing.exe',root/'rom',root/'lua',1,marker='x')
 raise AssertionError('missing executable')
except p.nes_runner.RunFailure as e:
 assert e.kind=='environment',e
 print('missing executable environment')
