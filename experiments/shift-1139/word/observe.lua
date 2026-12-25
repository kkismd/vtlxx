-- H: official target link (no symbols borrowed from the cross host).
local mem=emu.memType.nesMemory
local function read(a) return emu.read(a,mem) end
local function now() return emu.getState()['cpu.cycleCount'] end
local function val(i) return read(H.lo+i)+256*read(H.hi+i) end
local function cell(i) return read(H.regs+i*2)+256*read(H.regs+i*2+1) end
local begin,finish,stack0,depth0,shift0,spent=nil,nil,nil,nil,nil,nil
local peak,rws,port,initial=0,0,nil,{}
local function done()
 emu.log(string.format('WORD_METRIC body=%d shift=%d sp=%d depth=%d peak=%d mmio=%d',
                       finish-begin,spent or 0,stack0,depth0,peak,rws))
 emu.log('SHIFT1142_OK')
end
emu.addMemoryCallback(function(_,v)
 if begin and not finish then rws=rws+1;port=v end
end,emu.callbackType.read,0x4016,0x4016,mem)
emu.addMemoryCallback(function(pc)
 if pc==H.entry then
  assert(not begin, 'single invocation')
  begin=now();depth0=read(H.depth);stack0=emu.getState()['cpu.sp']
  assert(depth0==#H.prefix,'entry depth')
  for i,v in ipairs(H.prefix) do assert(val(i-1)==v,'entry prefix') end
  for i=0,0x54 do initial[i]=read(i) end
 end
 if begin and not finish then
  peak=math.max(peak,read(H.depth))
  if pc==H.shift then shift0=now() end
  if H.shift>0 and pc==H.after then
   assert(shift0,'missing shift');spent=now()-shift0
   assert(spent==H.cycles,'template cycles')
   if H.empty then error('empty guard admitted') end
   assert(val(read(H.depth)-1)==(H.bus and (port>>1) or H.expected),'shifted top')
  end
  if pc==H.last then
   finish=now();assert(not H.empty,'empty case returned')
   assert(stack0==emu.getState()['cpu.sp'],'return stack')
   assert(read(H.depth)==#H.prefix,'depth')
   for i,v in ipairs(H.prefix) do
    assert(val(i-1)==((H.seed and i==#H.prefix) and H.expected or v),'prefix / top')
   end
   if not H.seed then assert(cell(0)==(H.bus and (port>>1) or H.expected),'destination') end
   assert(cell(1)==0x81a7 and cell(2)==0x7055,'input / live')
   assert(rws==(H.bus and 1 or 0),'MMIO read count')
   assert(peak==H.peak,'value stack peak')
   done()
  end
 end
end,emu.callbackType.exec,H.entry,H.last,mem)
if H.empty then
 emu.addMemoryCallback(function()
  assert(begin and not finish and depth0==0 and shift0,'underflow guard')
  for i=0,0x54 do assert(read(i)==initial[i],'empty guard modified RAM') end
  spent=now()-shift0;assert(spent==8,'empty guard cycles');finish=now();done()
 end,emu.callbackType.exec,H.under,H.under,mem)
end
