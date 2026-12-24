-- L contains symbols derived from the packaged ROM and actual linker output.
local cols={0,15,16,31,32,47,48,63}
local n=0
local active,outer_time,entry_time,phase_time,phase_start=false,nil,nil,nil,nil
local times,entry_sp,min_sp,saved,hits,reads,cross={},nil,nil,{},{},{},{}
local ram=emu.memType.nesMemory
local function mem(a) return emu.read(a,ram) end
local function cycles() return emu.getState()['cpu.cycleCount'] end
local function reg(n) return L.ram.rt_regs+2*(n:byte()-65) end
local phases={'terrain','attrs','headers'}
local tw={}
for name,t in pairs(L.tables) do tw[t[1]]=name end
local function onpc(f,a,b) emu.addMemoryCallback(f,emu.callbackType.exec,a,b or a) end
local function equal(a,x,msg)
 local got=mem(a)
 assert(got==x,string.format('%s c=%s @%04x expected=%02x got=%02x',msg,tostring(cols[n]),a,x,got))
end
local function oracle(c,camera)
 local output, pal={},{}
 for r=0,14 do
  local id=(3*c+5*r+3*(c//16)+(c*r)%7)%16
  pal[r]=(id~(id//4))&3
  output[0x6a0+r]=pal[r]
  for q=0,3 do
   local a=(q<2 and 0x660 or 0x680)+2*r+(q%2)
   output[a]=1+((4*id+q)*13)%64
  end
 end
 local p=c%32
 local base=0x2000+0x400*(p//16)
 local m=p%16
 local left=base+2*m
 output[0x6d0]=left>>8;output[0x6d1]=left&255
 output[0x6d2]=(left+1)>>8;output[0x6d3]=(left+1)&255
 output[0x6d4]=(base+0x3c0)>>8
 output[0x6d5]=0x80|((camera//256)%2);output[0x6d6]=camera%256
 for a=0,7 do
  local addr=base+0x3c0+a*8+m//2
  local idx=(p//16)*64+8*a+m//2
  local v=1+(37*idx+121)%255
  -- Insert only visited quadrants individually, including the one-row tail.
  for row=a*2,math.min(14,a*2+1) do
   local shift=4*(row%2)+2*(m%2)
   v=(v&(~(3<<shift)))|(pal[row]<<shift)
  end
  output[0x6b0+a]=v
  output[0x6c0+a]=addr&255
 end
 return output
end
local outputs={}
local scratch={}
for char in ('ABDEFGHIJMPQRSTUX'):gmatch('.') do scratch[reg(char)]=true end
onpc(function()
 assert(not active)
 n=n+1; local c=assert(cols[n])
 local s=emu.getState()
 assert(not s['ppu.control.nmiOnVerticalBlank'] and not s['ppu.mask.backgroundEnabled'] and not s['ppu.mask.spritesEnabled'])
 equal(reg('C'),c,'driver column'); equal(reg('K'),(12*c)%256,'driver camera low')
 equal(reg('K')+1,(12*c)//256,'driver camera high')
 equal(reg('L'),0x1c,'live L poison low');equal(reg('L')+1,0xab,'live L poison high')
 equal(L.ram.rt_depth,2,'prefix depth')
 for i,val in ipairs({0x1357,0xbeef}) do
  equal(L.ram.rt_stack_lo+i-1,val&255,'prefix low');equal(L.ram.rt_stack_hi+i-1,val>>8,'prefix high')
 end
 for j=0,127 do equal(0x700+j,1+(37*j+121)%255,'initial shadow') end
 outputs=oracle(c,12*c)
 local count=0
 for a,_ in pairs(outputs) do equal(a,0xee,'output poison');count=count+1 end
 assert(count==98)
 saved={};for a=0,0x7ff do saved[a]=mem(a) end
 outer_time=cycles();active=true
 times={};reads={};cross={};hits={}
end,L.outer)
onpc(function()
 if not active then return end
 local s=emu.getState()
 entry_time=s['cpu.cycleCount']
 entry_sp=s['cpu.sp'];min_sp=entry_sp
 assert(entry_time-outer_time==6)
end,L.entries.prepare)
for i,name in ipairs(phases) do
 onpc(function()
  assert(not phase_start)
  phase_start=name;phase_time=cycles()
 end,L.entries[name])
 onpc(function()
  assert(phase_start==name and not times[name])
  times[name]=cycles()-phase_time;phase_start=nil
 end,L.entries.prepare+3*i)
end
-- Observe actual dynamic indexed reads of table payloads, not address guesses.
onpc(function(pc)
 if not active then return end
 local s=emu.getState()
 min_sp=math.min(min_sp or s['cpu.sp'],s['cpu.sp'])
 local op=mem(pc)
 if op==0xb9 or op==0xbd then
  local a=mem(pc+1)+256*mem(pc+2)
  local name=tw[a]
  if name then
   local idx=s[op==0xb9 and 'cpu.y' or 'cpu.x']
   reads[name]=(reads[name] or 0)+1
   if a%256+idx>=256 then cross[name]=(cross[name] or 0)+1 end
  end
 end
end,L.entries.rowput,L.entries.prepare+9)
emu.addMemoryCallback(function(a)
 if active and a>=0x2000 then error('unexpected MMIO access inside prepare') end
end,emu.callbackType.write,0x2000,0x4017,ram)
emu.addMemoryCallback(function(a)
 if active and a>=0x2000 then error('unexpected MMIO read inside prepare') end
end,emu.callbackType.read,0x2000,0x4017,ram)
emu.addMemoryCallback(function(a)
 if not active then return end
 a=a%0x800
 if outputs[a]~=nil then hits[a]=(hits[a] or 0)+1
 elseif a>=0x100 and a<0x200 then
  -- The NMOS JSR stack slots are checked against the observed low water at return.
 elseif not scratch[a] then error(string.format('non-target RAM write @%04x',a)) end
end,emu.callbackType.write,0,0x1fff,ram)
onpc(function()
 assert(active and not phase_start)
 local s=emu.getState()
 local total=s['cpu.cycleCount']-entry_time
 assert(s['cpu.sp']==entry_sp+2)
 local admin=total-times.terrain-times.attrs-times.headers
 assert(admin==3*6+6) -- shell's three JSRs and own RTS
 local except={}
 for a=0x660,0x6d6 do
  if outputs[a]~=nil then
   equal(a,outputs[a],'output');assert(hits[a]==1,string.format('output writes %x',a));except[a]=true
  end
 end
 -- Only listed scratch low bytes, actually used HW stack slots and 98 outputs may vary.
 for a in pairs(scratch) do except[a]=true end
 for a=min_sp+1,entry_sp+2 do except[0x100+a]=true end
 for a=0,0x7ff do if not except[a] then equal(a,saved[a],'non-target RAM') end end
 local map='MAP'..string.char(65+cols[n]//16)
 local mapreads=0;for _,k in ipairs({'MAPA','MAPB','MAPC','MAPD'}) do mapreads=mapreads+(reads[k] or 0) end
 assert(mapreads==15 and reads[map]==15,'one bank / 15 reads')
 for _,k in ipairs({'TL','BL','TR','BR','PAL'}) do assert(reads[k]==15,k..' lookups') end
 local keys={};for k in pairs(reads) do keys[#keys+1]=k end;table.sort(keys)
 local details={};for _,k in ipairs(keys) do details[#details+1]=k..':'..reads[k]..'/'..(cross[k] or 0) end
 emu.log(string.format('CASE c=%d camera=%d terrain=%d attr=%d header=%d admin=%d total=%d withJSR=%d entrySP=%02X minSP=%02X depth=%d',
  cols[n],12*cols[n],times.terrain,times.attrs,times.headers,admin,total,total+6,entry_sp,min_sp,mem(L.ram.rt_depth)))
 emu.log('PAGE c='..cols[n]..' reads/cross '..table.concat(details,' '))
 active=false
end,L.outer+3)
local frames=0
emu.addEventCallback(function()
 frames=frames+1
 if frames==10 then assert(n==8 and not active);emu.log('E1_SCROLL_PREPARE_OK') end
end,emu.eventType.endFrame)
