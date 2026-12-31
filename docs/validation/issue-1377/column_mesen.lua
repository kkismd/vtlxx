local M=emu.memType
local function hook(t,a,b,f) emu.addMemoryCallback(f,emu.callbackType[t],a,b,emu.cpuType.nes,M.nesMemory) end
local function wr(a,b) emu.write(a,b,M.nesInternalRam) end
local function rd(a) return emu.read(a,M.nesInternalRam) end
local enabled,armed=false,false
local N=0
local observed,expected,reads={}, {}, {}
local function see(d,a,v) if armed then observed[#observed+1]=('%s:%04x:%02x'):format(d,a,v) end end
local function want(d,a,v) expected[#expected+1]=('%s:%04x:%02x'):format(d,a,v) end

hook('write',0x2000,0x2007,function(a,v) if a==0x2000 then enabled=(v&128)~=0 end;see('w',a,v) end)
hook('read',0x2000,0x2007,function(a,v) see('r',a,0) end)
hook('write',0x4014,0x4014,function(a,v) see('w',a,v) end)
hook('read',0x390,0x3ad,function(a,v) if armed then reads[#reads+1]={a,v} end end)
hook('exec',0x8120,0x8120,function()
 if not enabled or N>=12 then return end
 local typ=N%3
 local hi=0x20+4*((N//3)%2)
 local lo=({0,30,14,8})[1+N//3]
 wr(0x386,typ==0 and 0 or 1);wr(0x388,3);wr(0x389,7);wr(0x38c,typ==2 and 1 or 0);wr(0x38e,hi);wr(0x38f,lo);wr(0x38a,0x37);wr(0x38b,0x81)
 for i=0,29 do wr(0x390+i,(i*19+N*31)&255) end
 observed={};expected={};reads={}
 if typ>0 then
  want('w',0x2003,0);want('w',0x4014,2);for i=0,255 do want('w',0x2004,rd(512+i)) end;want('r',0x2002,0)
  if typ==2 then
   want('w',0x2000,0x84)
   for j=0,1 do want('w',0x2006,hi);want('w',0x2006,lo+j)
    for i=0,29 do want('w',0x2007,(i*19+N*31)&255) end
   end
  end
  want('w',0x2000,0x81);want('w',0x2005,0x37);want('w',0x2005,0)
 end
 armed=true
end)
hook('exec',0x814e,0x814e,function()
 if not armed then return end
 armed=false
 assert(table.concat(observed,',')==table.concat(expected,','),'PPU sequence difference')
 local stripe=N%3==2
 -- Mesen read hooks expose actual indexed bus reads, no dummy addresses in this plane.
 assert(#reads==(stripe and 60 or 0),'read count '..#reads)
 if stripe then for j=0,59 do local i=j%30;assert(reads[j+1][1]==0x390+i and reads[j+1][2]==((i*19+N*31)&255),'fixed order mismatch') end end
 assert(rd(0x386)==0 and rd(0x388)==(N%3==0 and 3 or 7))
 N=N+1
 if N==12 then emu.log('PASS 12 independent physical bus cases: both NT, 4 addresses, distinct payload, read/write/dma order') end
end)
