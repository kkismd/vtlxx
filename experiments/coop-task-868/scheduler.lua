local function r(a) return emu.read(a,emu.memType.nesMemory) end
local function at(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local function sp() return emu.getState()['cpu.sp'] end
local expected=CASE==13 and {0,1,0,1,0} or {0,1,0,1}
local i,n,last,idle,tie=0,0,0,false,false
local done=false
local dormant,root={},nil
local function frame(lo,hi)
 local v={}
 for j=lo+1,hi do v[#v+1]=string.char(r(256+j)) end
 return table.concat(v)
end
local tops={[0]=223,[1]=63}
local function frames()
 if root then assert(root==frame(251,255)) end
 for j,v in pairs(dormant) do assert(v.bytes==frame(v.sp,tops[j])) end
end
at(COOP_START,function() assert(sp()==251);root=frame(251,255) end)
at(COOP_NEXT,function()
 frames()
 if r(PENDING)>0 then
  local j=r(SELECTED);local a=r(TASK_SP+j)
  dormant[j]={sp=a,bytes=frame(a,tops[j])}
 end
end)
local active
local seen={}
at(BODY,function() assert(active and sp()==active.sp-5) end)
at(NMI_RTI,function() assert(active and sp()==active.sp);active.returning=true end)
local function enter()
 frames()
 local s=emu.getState()
 local a=sp()
 local reg=a>=224 and 2 or (a>=64 and 0 or 1)
 if not seen[reg] then emu.log(string.format('NMI region=%d entrySP=%02x AXY=%02x/%02x/%02x P=%02x PC=%04x',reg,a,s['cpu.a'],s['cpu.x'],s['cpu.y'],r(257+a),r(258+a)+256*r(259+a))) end
 seen[reg]=true
 assert(not active)
 active={sp=a,a=s['cpu.a'],x=s['cpu.x'],y=s['cpu.y'],p=r(257+a),pc=r(258+a)+256*r(259+a)}
end
-- Register once per distinct interrupted PC, rather than calling Lua on every instruction.
local watched={}
local function watch()
 local addr=active.pc
 if watched[addr] then return end
 watched[addr]=true
 at(addr,function()
  if active and active.returning and active.pc==addr then
   local s=emu.getState()
   assert(sp()==active.sp+3 and active.a==s['cpu.a'] and active.x==s['cpu.x'] and active.y==s['cpu.y'] and (active.p & 0xcf)==(s['cpu.ps'] & 0xcf))
   active=nil;frames()
  end
 end)
end
local function event()
 frames();dormant[r(SELECTED)]=nil
 i=i+1
 assert(expected[i]==r(SELECTED),'dispatch '..i)
 local times=({[11]={0,1,2,257},[12]={0,1,4,4},[13]={0,1,2,4,4}})[CASE]
 assert(times[i]==n,"dispatch time "..n)
 emu.log('dispatch '..r(SELECTED)..' nmi='..n)
end
at(ENTRY0,event);at(ENTRY1,event);at(RESTORE_TASK,event)
at(NMI,function() n=n+1;enter();watch() end)
at(SAMPLED,function()
 assert(n-last<256)
 last=n
end)
at(COOP_DISPATCH,function()
 assert(sp()==r(SCHEDULER_SP))
 if r(SLOT_STATE)==2 and r(SLOT_STATE+1)==2 then idle=true end
 if r(SLOT_STATE)==3 and r(SLOT_STATE+1)==3 then
  assert(r(SELECTED)==(CASE==12 and 1 or 0))
  tie=true
 end
end)
at(COOP_DONE,function()
 assert(r(SLOT_STATE)==4 and r(SLOT_STATE+1)==4 and i==#expected)
 assert(CASE==11 or (idle and tie))
 assert(seen[0] and seen[1] and seen[2] and not active);frames()
 assert(n==({[11]=257,[12]=4,[13]=4})[CASE])
 root=nil
 done=true
end)
at(ROOT_RETURN,function()
 assert(done and sp()==255 and r(MARKER)==165)
 emu.log('VTLXX_COOP_917_COMPLETE')
end)
