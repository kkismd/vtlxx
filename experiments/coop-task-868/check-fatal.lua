-- Independent case oracle: dispatch count, actually entered tasks, depth at halt.
local dispatches={0,1,1,1,1,1,3,1,5}
local launches={0,1,1,1,1,1,2,0,2}
local depths={1,0,2,1,1,1,1,1,1}
local function read(a) return emu.read(a,emu.memType.nesMemory) end
local function exec(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local d, n, stopped, done = 0,0,false,false
exec(COOP_DISPATCH,function()
  assert(not stopped)
  d=d+1
  assert(d<=dispatches[CASE],'unexpected dispatch')
end)
for _,a in ipairs({ENTRY0,ENTRY1}) do
  exec(a,function()
    assert(not stopped)
    n=n+1
    assert(n<=launches[CASE],'unexpected task launch')
  end)
end
exec(ROOT_CONTINUE,function() error('unexpected normal root return') end)
exec(HALT,function()
  assert(not stopped and read(REASON)==CASE and read(MARKER)==0 and read(RT_DEPTH)==depths[CASE])
  assert(d==dispatches[CASE] and n==launches[CASE])
  stopped=true
end)
emu.addEventCallback(function()
  if stopped and not done then
    assert(read(MARKER)==0)
    done=true
    emu.log(string.format('fatal case=%d reason=%d dispatch=%d launched=%d depth=%d marker=%d',
      CASE,read(REASON),d,n,read(RT_DEPTH),read(MARKER)))
    emu.log('VTLXX_COOP_917_COMPLETE')
  end
end,emu.eventType.endFrame)
