from pathlib import Path
import portable_probe as p
root=Path('.tmp/issue-893').resolve()
agent=root/'release/mesen-agent.exe'; rom=root/'fixture.nes'
script=root/'timeout.lua';script.write_text('while true do end\n')
try:
 p.nes_runner.run(agent,rom,script,12,marker='never',timeout=8)
 raise AssertionError('Lua infinite loop passed')
except p.nes_runner.RunFailure as e:
 print('Lua loop:',e.kind,str(e))
try:
 p.nes_runner.run(agent,rom,Path('crates/vtlxx/tests/fixtures/nes/check.lua').resolve(),1000000,marker='never',timeout=4)
 raise AssertionError('watchdog passed')
except p.nes_runner.RunFailure as e:
 print('watchdog:',e.kind,str(e))
