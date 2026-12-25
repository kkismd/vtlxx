-- H contains linked symbols and expected data for this one ROM.
local ram=emu.memType.nesMemory
local function rd(a) return emu.read(a,ram) end
local function reg(c) return H.regs+2*(c:byte()-65) end
local function cell(c) local a=reg(c);return rd(a)+256*rd(a+1) end
local start,last,active=nil,nil,false
local shift_at,shift_cycles=nil,nil
local depth0,peak,sp0,minsp=nil,0,nil,255
local accesses,port={},nil
local function watch(kind,name,a)
 emu.addMemoryCallback(function(_,v)
  if not active then return end
  table.insert(accesses,name)
  if name=='r' then port=v else assert(v==(port>>4),'write value / order') end
 end,kind,a,a,ram)
end
if H.bus then
 watch(emu.callbackType.read,'r',0x4016)
 watch(emu.callbackType.write,'w',0x2003)
end
emu.addMemoryCallback(function(pc)
 if pc==H.start then
  assert(not active and not start,'single call')
  active=true
  local s=emu.getState()
  start=s['cpu.cycleCount'];sp0=s['cpu.sp'];depth0=rd(H.depth)
 end
 if active then
  local s=emu.getState()
  if H.n>0 and pc==H.start+2 then shift_at=s['cpu.cycleCount'] end
  if H.n>0 and pc==H.start+2+H.n then
   shift_cycles=s['cpu.cycleCount']-shift_at
   assert(shift_cycles==2*H.n,'shift-only cycles')
  end
  peak=math.max(peak,rd(H.depth));minsp=math.min(minsp,s['cpu.sp'])
  if pc==H.last then
   last=s['cpu.cycleCount']
   assert(rd(H.depth)==2 and depth0==2 and peak==2,'value stack')
   assert(rd(H.lo)==0x57 and rd(H.hi)==0x13 and rd(H.lo+1)==0xef and rd(H.hi+1)==0xbe,'prefix')
   assert(cell('K')==0x02af and cell('B')==0xc697,'input')
   if H.bus then
    assert(table.concat(accesses)=='rww','MMIO count / order')
    assert(cell('A')==0x5a00+(port>>4),'fixed working value')
   elseif H.q then
    assert(cell('N')==42 and cell('T')==0x7d20,'quotient/live scratch')
   else
    assert(cell('A')==0x5a00+H.expect,'shift result')
   end
   assert(last-start==H.cycles and minsp==sp0,'cycle or stack delta')
   active=false
  end
 end
end,emu.callbackType.exec,H.start,H.last)
emu.addMemoryCallback(function(_,v)
 if v==0x55 then
  assert(not active and last,'body never completed')
  emu.log(string.format('SHIFT_METRIC %d %d %d %d %d shift=%d accesses=%s',last-start,sp0,minsp,depth0,peak,shift_cycles or 0,table.concat(accesses)))
  emu.log('SHIFT1141_OK')
 end
end,emu.callbackType.write,0x610,0x610,ram)
