do
 local frame,prev,last,active=0,nil,nil,false
 local cycles={}
 local function clock() return emu.getState()['cpu.cycleCount'] end
 local function mark(kind,t)
  if not active or kind==prev then return end
  t=t or clock()
  if prev then cycles[prev]=(cycles[prev] or 0)+t-last end
  prev,last=kind,t
 end
 local function hook(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
 local function emit()
  local line='PROFILE '..frame
  for _,k in ipairs({'work','manage','idle','stall','nmi','end'}) do line=line..' '..(cycles[k] or 0) end
  emu.log(line);cycles={}
 end
 hook(COOP_START,function() active=true;mark('manage') end)
 for a,k in pairs(classes) do hook(a,function() mark(k) end) end
 if CASE==14 then
  hook(COOP_WAIT,function() mark('manage') end)
  hook(COOP_DISPATCH,function()
   if active then
    local a=emu.read(SLOT_STATE,emu.memType.nesMemory)
    local b=emu.read(SLOT_STATE+1,emu.memType.nesMemory)
    if (a==2 or a==4) and (b==2 or b==4) and (a==2 or b==2) then mark('idle') else mark('manage') end
   end
  end)
  hook(FINISH0,function() mark('manage') end)
  hook(FINISH1,function() mark('manage') end)
 else
  hook(IDLE,function() mark('idle') end)
  hook(FRAME,function() mark('manage') end)
 end
 local interrupted=nil
 hook(NMI,function()
  if active then
   interrupted=prev
   mark('nmi',clock()-7)
   emit();frame=frame+1
  end
 end)
 hook(NMI_RTI,function() if active then mark(interrupted,clock()+6) end end)
 hook(ROOT_CONTINUE,function() mark('end') end)
 hook(ROOT_RETURN,function() mark('stop');emit();active=false end)
end
do
 local function stamp() return emu.getState()['cpu.cycleCount'] end
 local function at(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
 local n=0
 at(NMI,function() n=n+1 end)
 local idle_once=false
 local window={}
 local function time(k) window[k]={stamp(),n} end
 local function record(k,endpoint)
  local t=window[k]
  if t then
   emu.log(string.format('SLICE %s %s %d %d %d',k,endpoint,t[2],n,stamp()-t[1]))
   window[k]=nil
  end
 end
 at(COOP_START,function() time('start') end)
 at(ENTRY0,function() record('start','entry0') end)
 at(BATTLE,function() time('finish') end)
 at(ROOT_CONTINUE,function() record('finish','root_continue') end)
 if CASE==14 then
  at(COOP_WAIT,function() time('wait') end)
  for _,x in ipairs({ENTRY1,RESUME0,SECOND0,LANDING,AGAIN0,BATTLE}) do
   at(x,function() record('wait',string.format('%04x',x)) end)
  end
  at(COOP_DISPATCH,function()
   local a=emu.read(SLOT_STATE,emu.memType.nesMemory)
   local b=emu.read(SLOT_STATE+1,emu.memType.nesMemory)
   if window.idle and window.idle[2]==n then record('idle','dispatch');idle_once=true end
   if not idle_once and a==2 and b==2 then time('idle') end
   if a==3 or b==3 then time('scan') end
  end)
  at(RESTORE_TASK,function() record('scan','restore_task') end)
 else
  local min=255
  local running=false
  at(COOP_START,function() running=true end)
  emu.addMemoryCallback(function(a) if running then min=math.min(min,a-257) end end,
    emu.callbackType.write,256,511,emu.memType.nesMemory)
  at(ROOT_RETURN,function() emu.log('CONTROL_MIN_SP '..min) end)
 end
end
