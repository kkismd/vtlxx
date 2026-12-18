-- Tested expectations: 3 distinct consecutive VBlank frames, +1 each,
-- RTI restores interrupted state, then root marker / RTS / normal halt.
local function read(a) return emu.read(a, emu.memType.nesMemory) end
local function word(a) return read(a)+256*read(a+1) end
local function exec(a, f) emu.addMemoryCallback(f, emu.callbackType.exec, a) end
local function write(a, f)
  emu.addMemoryCallback(f, emu.callbackType.write, a, a, emu.memType.nesMemory)
end
local sets, entries, returns, markers = 0, 0, 0, 0
local reset, init, driver, enabled, root_rts, root_return, halted = false,false,false,false,false,false,false
local active, prior_frame
local minimum = {root=255, task0=0xdf, task1=0x3f}
local function sample(sp)
  local region = sp>=0xe0 and 'root' or (sp>=0x40 and 'task0' or 'task1')
  assert(sp >= ({root=0xec,task0=0xcc,task1=0x2c})[region], 'outside audited stack')
  minimum[region]=math.min(minimum[region],sp)
  return region
end
local expected = {
  'scheduler','dispatch0','entry0','inner0','wait0','next0',
  'dispatch1','entry1','inner1','wait1','next1',
  'dispatch2','restore0','resume0','outer0','finish0','next2',
  'dispatch3','restore1','resume1','outer1','finish1','next3',
  'dispatch4','all done','root continue','marker','root RTS','RESET continue','halt',
}
local event_index = 0
local function step(name,sp)
  event_index=event_index+1
  assert(expected[event_index]==name, 'trace expected '..tostring(expected[event_index])..' got '..name)
  sample(sp)
  emu.log(string.format('step %s SP=%02X',name,sp))
end
local function snap(sp,top)
  local bytes={}
  for i=sp+1,top do bytes[#bytes+1]=string.char(read(0x100+i)) end
  return table.concat(bytes)
end
local top={[0]=0xdf,[1]=0x3f}
local dormant={}
local root_frame
local scheduler_sp
local function check_frames()
  if root_frame then assert(root_frame==snap(0xfb,0xff), 'root frame changed') end
  for i,v in pairs(dormant) do
    assert(v.bytes==snap(v.sp,top[i]), 'inactive task frame changed '..i)
  end
end
local function sp() return emu.getState()['cpu.sp'] end
exec(COOP_START,function()
  assert(sp()==0xfb)
  root_frame=snap(0xfb,0xff)
  step('scheduler',sp())
end)
exec(COOP_DISPATCH,function()
  check_frames()
  scheduler_sp=read(SCHEDULER_SP)
  assert(sp()==0xfb and sp()==scheduler_sp)
  assert(read(RT_DEPTH)==0 and read(PENDING)==0, 'dirty dispatch')
  assert(read(RECEIVED)==({0,1,255,0,0})[read(STAGE)+1], 'scheduler did not receive wait')
  step('dispatch'..read(STAGE),sp())
end)
for i,points in pairs({[0]={ENTRY0,INNER0,RESUME0,AFTER_INNER0,FINISH0},
                        [1]={ENTRY1,INNER1,RESUME1,AFTER_INNER1,FINISH1}}) do
  for j,name in ipairs({'entry','inner','resume','outer','finish'}) do
    exec(points[j],function()
      check_frames()
      assert(sp()==top[i]-({2,4,4,2,0})[j])
      step(name..i,sp())
    end)
  end
end
exec(COOP_WAIT,function()
  check_frames()
  local i=read(STAGE)
  assert(i<2 and sp()==top[i]-6)
  dormant[i]={sp=sp(),bytes=snap(sp(),top[i])}
  assert(read(RT_DEPTH)==1 and word(RT_STACK)==({1,255})[i+1], 'wait input')
  step('wait'..i,sp())
end)
exec(COOP_NEXT,function()
  check_frames()
  local stage=read(STAGE)
  if stage<2 then
    assert(read(TASK_SP+stage)==dormant[stage].sp)
    assert(read(PENDING)==({1,255})[stage+1], 'pending wait mismatch')
    emu.log('accepted wait '..read(PENDING))
  end
  assert(read(RT_DEPTH)==0)
  assert(sp()==scheduler_sp)
  step('next'..stage,sp())
end)
exec(RESTORE_TASK,function()
  check_frames()
  local i=read(STAGE)-2
  assert(dormant[i] and sp()==dormant[i].sp)
  assert(word(0x101+sp())+1==({[0]=RESUME0,[1]=RESUME1})[i], 'saved continuation PC')
  dormant[i]=nil
  step('restore'..i,sp())
end)
exec(COOP_DONE,function()
  check_frames()
  assert(not next(dormant) and sp()==scheduler_sp)
  step('all done',sp())
  root_frame=nil
end)
exec(ROOT_CONTINUE,function()
  assert(sp()==0xfd and read(RT_DEPTH)==0 and read(REASON)==0)
  step('root continue',sp())
end)

local shared = 0
for i,pair in ipairs({{SAW_A1,0x1234},{SAW_STORAGE1,0x5678},
                        {SAW_A0,0xabcd},{SAW_STORAGE0,0xbeef}}) do
  exec(pair[1], function()
    assert(i==shared+1 and read(RT_DEPTH)==1 and word(RT_STACK)==pair[2], 'shared Cell mismatch')
    shared=shared+1
    emu.log(string.format('shared read %04X',pair[2]))
  end)
end
exec(RESET, function() reset=true end)
exec(INIT, function() assert(reset and not driver); init=true end)
exec(DRIVER, function()
  assert(init and not driver and emu.getState()['cpu.sp']==0xfd, 'root entry')
  driver=true
end)
write(0x2001, function(_,v) assert(v==0, 'rendering enabled') end)
write(0x2000, function(_,v)
  if (v & 0x80)~=0 then
    assert(driver and not enabled and sets==1 and read(TICK)==0 and read(MARKER)==0, 'bad enable order')
    enabled=true
  end
end)
write(TICK, function(_,v)
  if not enabled then
    -- RESET clears this BSS byte before the root explicitly initializes it.
    assert(v==0)
    if driver then sets=sets+1 end
  else
    assert(active and active.body, 'tick written outside NMI body')
    assert(v==active.tick or (v==active.tick+1 and not active.increment), 'wrong tick write')
    if v==active.tick+1 then active.increment=true end
  end
end)
exec(NMI, function()
  local s=emu.getState()
  local frame, sl = s['ppu.frameCount'],s['ppu.scanline']
  assert(enabled and not active and not root_rts and entries<3, 'unexpected NMI')
  assert(sl>=241 and sl<=242 and (not prior_frame or frame==prior_frame+1), 'not consecutive VBlank')
  local sp=s['cpu.sp']
  assert(read(TICK)==entries, 'invalid NMI entry')
  check_frames()
  local region=sample(sp)
  assert(region==({'task0','task1','root'})[entries+1], 'NMI in wrong stack')
  prior_frame=frame
  active={sp=sp, pc=word(0x102+sp), p=read(0x101+sp),
          a=s['cpu.a'], x=s['cpu.x'], y=s['cpu.y'], tick=entries}
  entries=entries+1
  emu.log(string.format('NMI %d frame=%d scanline=%d tick=%d return=%04X SP=%02X',
    entries,frame,sl,active.tick,active.pc,sp))
end)
exec(BODY, function()
  local sp=emu.getState()['cpu.sp']
  assert(active and not active.body and sp==active.sp-5, 'wrong wrapper/body entry')
  sample(sp)
  active.body=true
end)
exec(NMI_RTI, function()
  assert(active and active.increment and emu.getState()['cpu.sp']==active.sp, 'wrong RTI path')
end)
emu.addMemoryCallback(function(a)
  if active and a==active.pc then
    local s=emu.getState()
    assert(active.increment and read(TICK)==active.tick+1, 'tick did not increment once')
    assert(s['cpu.sp']==active.sp+3 and s['cpu.a']==active.a and s['cpu.x']==active.x
      and s['cpu.y']==active.y and (s['cpu.ps'] & 0xcf)==(active.p & 0xcf), 'RTI did not restore CPU')
    active=nil
    returns=returns+1
    emu.log(string.format('RTI %d SP=%02X tick=%d',returns,s['cpu.sp'],read(TICK)))
    check_frames()
  end
end,emu.callbackType.exec,0x8000,0xffff)
write(MARKER, function(_,v)
  if v==0 then return end
  assert(v==0xa5 and not active and entries==3 and returns==3, 'early root marker')
  markers=markers+1
  step('marker',sp())
end)
exec(ROOT_RTS, function()
  assert(markers==1 and emu.getState()['cpu.sp']==0xfd, 'root RTS without marker')
  root_rts=true
  step('root RTS',sp())
end)
exec(ROOT_RETURN, function()
  assert(root_rts and emu.getState()['cpu.sp']==0xff, 'root did not return to RESET continuation')
  root_return=true
  step('RESET continue',sp())
end)
exec(HALT, function()
  assert(root_return and emu.getState()['cpu.a']==0 and read(TICK)==3 and read(MARKER)==0xa5, 'not normal halt')
  halted=true
  step('halt',sp())
end)
local done=false
emu.addEventCallback(function()
  if halted and not done then
    done=true
    assert(entries==3 and returns==3 and markers==1 and event_index==#expected and shared==4)
    emu.log(string.format('normal halt tick=%d marker=%02X minSP root=%02X task0=%02X task1=%02X',
      read(TICK),read(MARKER),minimum.root,minimum.task0,minimum.task1))
    emu.log('VTLXX_COOP_917_COMPLETE')
  end
end,emu.eventType.endFrame)
