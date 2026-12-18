local function r(a) return emu.read(a,emu.memType.nesMemory) end
local function at(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local function sp() return emu.getState()['cpu.sp'] end
local n,i,last=0,0,0
local events={{ENTRY0,0},{ENTRY1,0},{RESUME0,2},{SECOND0,3},{LANDING,62},{AGAIN0,62},{BATTLE,92},{ROOT_RETURN,92}}
local measuring=false
at(COOP_START,function() measuring=true end)
at(NMI,function() n=n+1 end)
-- Observe literal RAM writes to the two planes of @(7); exclude startup clear.
local lo,hi=RT_STORAGE+7,RT_STORAGE+263
local writes={{0,0,0x78},{0,0,0x56},{0,1,0xef},{0,1,0xbe},
              {3,0,0xf0},{3,0,0xbe},{62,0,0xf1},{62,0,0xbe}}
local nw=0
local function storage_write(addr,value)
 if not measuring then return end
 nw=nw+1
 local w=writes[nw]
 assert(w and addr==(nw%2==1 and lo or hi) and n==w[1] and value==w[3], 'unexpected @(7) write '..nw)
 emu.log(string.format('@(7) write %d addr=%04x byte=%02x NMI=%d ',nw,addr,value,n))
end
for _,addr in ipairs({lo,hi}) do
 emu.addMemoryCallback(storage_write,emu.callbackType.write,addr,addr,emu.memType.nesMemory)
end

local waits={{0,DUE_G,1},{2,DUE_S,60},{2,DUE_G,1},{61,DUE_G,1},{62,DUE_S,30}}
local wi=0
for _,a in ipairs({DUE_G,DUE_S}) do
 emu.addMemoryCallback(function(addr,v)
  if not measuring then return end
  wi=wi+1
  local t=waits[wi]
  assert(t and n==t[1] and addr==t[2] and v==(254+n+t[3])%256)
 end,emu.callbackType.write,a,a,emu.memType.nesMemory)
end
for _,q in ipairs(events) do
 local a=q[1]
 at(a,function()
  i=i+1;assert(events[i][1]==a and events[i][2]==n and r(RT_DEPTH)==0)
  emu.log(string.format('event %d PC=%04x NMI=%d',i,a,n))
  if a==ROOT_RETURN then
   assert(nw==#writes and r(lo)+256*r(hi)==0xbef1, "missing @(7) update or wrong final value")
   assert(wi==5 and r(GAME)==4 and r(SCENE)==2 and sp()==255 and r(MARKER)==165)
   emu.log('VTLXX_COOP_917_COMPLETE')
  end
 end)
end
for _,p in ipairs({{SAW_A0,0xabcd},{SAW_STORAGE0,0xbeef},{SAW_A1,0x1234},{SAW_STORAGE1,0x5678}}) do
 at(p[1],function() assert(r(RT_DEPTH)==1 and r(RT_STACK)+256*r(RT_STACK+1)==p[2]) end)
end
