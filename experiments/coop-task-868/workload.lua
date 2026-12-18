local function r(a) return emu.read(a,emu.memType.nesMemory) end
local function at(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
local function sp() return emu.getState()['cpu.sp'] end
local n,i,last=0,0,0
local events={{ENTRY0,0},{ENTRY1,0},{RESUME0,2},{SECOND0,3},{LANDING,62},{AGAIN0,62},{BATTLE,92},{COOP_DONE,92},{ROOT_RETURN,92}}
local minima={255,223,63}
local measuring=false
at(COOP_START,function() measuring=true;minima[1]=sp() end)
emu.addMemoryCallback(function(a)
 if not measuring then return end
 local s=a-257;local j=a>=480 and 1 or a>=320 and 2 or 3
 minima[j]=math.min(minima[j],s)
end,emu.callbackType.write,256,511,emu.memType.nesMemory)
-- Observe literal RAM writes to the two planes of @(7); exclude startup clear.
local lo,hi=RT_STORAGE+7,RT_STORAGE+263
local writes={{0,0,0x78},{0,0,0x56},{0,1,0xef},{0,1,0xbe},
              {3,0,0xf0},{3,0,0xbe},{62,0,0xf1},{62,0,0xbe}}
local nw=0
local function storage_write(addr,value)
 if not measuring then return end
 nw=nw+1
 local w=writes[nw]
 assert(w and addr==(nw%2==1 and lo or hi) and n==w[1] and r(SELECTED)==w[2] and value==w[3], 'unexpected @(7) write '..nw)
 emu.log(string.format('@(7) write %d addr=%04x byte=%02x NMI=%d task=%d',nw,addr,value,n,r(SELECTED)))
end
for _,addr in ipairs({lo,hi}) do
 emu.addMemoryCallback(storage_write,emu.callbackType.write,addr,addr,emu.memType.nesMemory)
end
local waits={{0,0,1},{2,1,60},{2,0,1},{61,0,1},{62,1,30}}
local wi=0
at(UPDATED,function()
 local count=r(RECEIVED)
 if count~=0 then
  wi=wi+1;local w=waits[wi];assert(n==w[1] and r(SELECTED)==w[2] and count==w[3] and r(RT_DEPTH)==0)
 end
end)
at(NMI,function()
 n=n+1
 if n==1 or n==2 then assert(r(SELECTED)==1 and sp()<64 and r(SLOT_STATE)==2) end
end)
at(SAMPLED,function() assert(n-last<256);last=n end)
local tie,idle,skip=false,false,false
at(COOP_DISPATCH,function()
 local a,b=r(SLOT_STATE),r(SLOT_STATE+1)
 if a==3 and b==3 then assert(n==62 and r(SELECTED)==0);tie=true end
 if a==2 and b==2 then idle=true end
 if a==4 and b==2 then skip=true end
end)
for _,q in ipairs(events) do
 local a=q[1]
 at(a,function()
  i=i+1;assert(events[i][1]==a and events[i][2]==n and r(RT_DEPTH)==0)
  emu.log(string.format('event %d PC=%04x NMI=%d',i,a,n))
  if a==ROOT_RETURN then
   assert(nw==#writes and r(lo)+256*r(hi)==0xbef1, "missing @(7) update or wrong final value")
   assert(wi==5 and minima[1]>=236 and minima[2]>=204 and minima[3]>=44 and tie and idle and skip and sp()==255 and r(MARKER)==165 and r(SLOT_STATE)==4 and r(SLOT_STATE+1)==4)
   emu.log(string.format('sampled SP %02x/%02x/%02x',table.unpack(minima)))
   emu.log('VTLXX_COOP_917_COMPLETE')
  end
 end)
end
for _,p in ipairs({{SAW_A0,0xabcd},{SAW_STORAGE0,0xbeef},{SAW_A1,0x1234},{SAW_STORAGE1,0x5678}}) do
 at(p[1],function() assert(r(RT_DEPTH)==1 and r(RT_STACK)+256*r(RT_STACK+1)==p[2]) end)
end
