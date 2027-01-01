"""Independent fault controls: isolated PRG mutations, never alter candidate."""
import os,hashlib,json,subprocess
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'products/maze.nes'
R=H/'win-ledger/run.lua'
D=H/'scene-negatives';D.mkdir(exist_ok=True)
rom=P.read_bytes();assert hashlib.sha256(rom).hexdigest()=='368cd17c12c48c5ec40c6793607e085052cde41c6924e32a56156da9c684ee1c'
mesen=Path(os.environ['MESEN'])
cases=[
 ('skip-ack-wait',0x9abb,'adb803','4cc89a','request cleared before transfer completed'),
 ('ack-while-nmi-enabled',0x989f,'8d0020','eaeaea','ack before NMI disabled'),
 ('seed-truncated',0x9d00,'adce03','a908ea','initial state'),
 ('fresh-wait-after-disable',0x9ac2,'4cc89a','205081','blocked in fresh wait'),
]
for name,pc,before,after,reason in cases:
 out=D/name;out.mkdir(exist_ok=True);(out/'home').mkdir(exist_ok=True)
 offset=16+pc-0x8000
 data=bytearray(rom); b=bytes.fromhex(before); a=bytes.fromhex(after);assert len(a)==len(b) and data[offset:offset+len(b)]==b
 data[offset:offset+len(a)]=a
 m=out/'fault.nes';m.write_bytes(data)
 src=R.read_text().replace(str(H/'win-ledger/ledger.log'),str(out/'ledger.log'))
 if name=='fresh-wait-after-disable':
    src+='\nemu.addEventCallback(function() if frame()==22 and request_at and ack_at and not enabled and mask==0 then emu.log("blocked in fresh wait") end end,emu.eventType.endFrame)\n'
 l=out/'run.lua';l.write_text(src)
 cmd=[mesen,m,'--home',out/'home','--lua',l,'--lua-allow-io','--frames','30','--lua-timeout','60','--timeout','100','--pc']
 p=subprocess.run(cmd,capture_output=True,timeout=110)
 (out/'log.jsonl').write_bytes(p.stdout);(out/'stderr.log').write_bytes(p.stderr)
 log=next(x for x in map(json.loads,p.stdout.splitlines()) if x.get('event')=='lua_log')
 ledger=(out/'ledger.log').read_text()
 assert reason in (log['text']+ledger),(name,reason,log['text'][-1500:],ledger[-1500:])
 if name=='fresh-wait-after-disable':
    assert log['error_count']==0 and 'FGOWNER' not in ledger
 else:assert log['error_count']>=1
 print(name,reason,hashlib.sha256(data).hexdigest(),flush=True)
