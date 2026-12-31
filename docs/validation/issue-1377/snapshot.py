import json,re,sys,subprocess,os,pathlib
out=pathlib.Path(sys.argv[1]);d=out/'snapshot';d.mkdir(exist_ok=True);src=(out/'natural-win/run.lua').read_text()
seed="""local captured=false
hook('exec',tickpc-9,tickpc-9,function()
 if captured then return end
 captured=true
 local a=emu.getState();local reg={}
 for k,v in pairs(a) do if k:match('^cpu%.') then reg[#reg+1]=k..'='..tostring(v) end end
 emu.log('REG '..table.concat(reg,','))
 local b={};for i=0,2047 do b[#b+1]=string.format('%02x',rd(i)) end
 emu.log('RAM '..table.concat(b))
end)
"""
(d/'run.lua').write_text(src+seed);p=subprocess.run([os.environ['MESEN'],out/'release-maze.nes','--home',str(d),'--frames','24','--lua',str(d/'run.lua'),'--timeout','50'],capture_output=True,check=True)
e=next(json.loads(s) for s in p.stdout.splitlines() if json.loads(s).get('event')=='lua_log');assert e['error_count']==0
for line in e['text'].splitlines():
 if line.startswith('REG '):print(line);(d/'reg.txt').write_text(line)
 if line.startswith('RAM '):(d/'ram.bin').write_bytes(bytes.fromhex(line[4:]))
assert (d/'ram.bin').stat().st_size==2048
