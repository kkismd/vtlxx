import subprocess
from pathlib import Path
r=Path('.tmp/issue-893').resolve(); u=r/'日本語 空間'
base=[str(r/'release/mesen-agent.exe'),str(r/'fixture.nes'),'--home',str(r/'path-home'),'--frames','12','--timeout','10','--lua',str(Path('crates/vtlxx/tests/fixtures/nes/check.lua').resolve()),'--screenshot',str(r/'path-image.png')]
for name,ix,value in [('baseline',None,None),('exe',0,u/'agent 試験.exe'),('rom',1,u/'ROM 検査.nes'),('home',3,u/'home'),('lua',9,u/'Lua 検査.lua'),('png',11,u/'画像.png')]:
 args=base.copy()
 if ix is not None: args[ix]=str(value)
 p=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
 print(name,p.returncode,p.stdout.decode('utf8',errors='replace')[-500:].replace('\n',' '),p.stderr.decode('utf8',errors='replace')[-200:])
