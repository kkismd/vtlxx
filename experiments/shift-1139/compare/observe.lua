-- Execute callbacks read the cycle counter before the corresponding instruction.
local mem=emu.memType.nesMemory
local function rd(a) return emu.read(a,mem) end
local function state() return emu.getState() end
local function cell(i) return rd(H.regs+2*i)+256*rd(H.regs+2*i+1) end
local function prefix()
 assert(rd(H.depth)==2 and rd(H.lo)==0x57 and rd(H.hi)==0x13 and
        rd(H.lo+1)==0xef and rd(H.hi+1)==0xbe,'stack prefix/depth')
end
local k,n,y,l,i,active,waiting
local start,cut,opstart,optime,enter_sp,min_sp,peak,reads,crossings=0,0,0,0,0,0,0,0,0
local branch_target,branch_cross,bit,subtract=nil,0,0,0
local function done()
 if i==#H.cases then emu.log('CAM1143_OK') end
end
i=0
emu.addMemoryCallback(function(pc)
 if pc==H.entry then
  assert(not active and not waiting and i<#H.cases,'unexpected invocation')
  i=i+1; k,y,l,n=table.unpack(H.cases[i]); prefix()
  assert(cell(13)==0xfe93 and cell(19)==0x7d14 and cell(10)==k,'input')
  start=state()['cpu.cycleCount'];enter_sp=state()['cpu.sp'];min_sp=enter_sp
  branch_cross=0;branch_target=nil;bit=0;subtract=0
  peak=2;active=true;optime=0;reads=0;crossings=0;cut=nil
 end
 if active then
  local st=state();local t=st['cpu.cycleCount']
  min_sp=math.min(min_sp,st['cpu.sp']); peak=math.max(peak,rd(H.depth))
  if branch_target==pc then branch_cross=branch_cross+1 end
  branch_target=nil
  if pc>=H.entry and pc<H.last and rd(pc)%32==16 then
   local disp=rd(pc+1);if disp>127 then disp=disp-256 end
   local target=pc+2+disp
   if math.floor((pc+2)/256)~=math.floor(target/256) then branch_target=target end
  end
  if pc==H.bit then bit=bit+1 end
  if pc==H.subtract then subtract=subtract+1 end
  if pc==H.op then opstart=t end
  if pc==H.opend then optime=t-opstart end
  if pc==H.cut then cut=t end
  if H.tab and rd(pc)==0xb9 and pc>=H.entry and pc<H.cut then
   local base=rd(pc+1)+256*rd(pc+2); reads=reads+1
   if base%256+st['cpu.y']>255 then crossings=crossings+1 end
  end
  if pc==H.last then
   assert(cut and st['cpu.sp']==enter_sp,'cut/return stack')
   assert(cell(13)==n,'full-width N')
   assert(cell(19)==(H.scratch and (0x7d00+16*math.floor(k/256)) or 0x7d14),'T live / TL scratch')
   assert(cell(10)==k and cell(24)==y and cell(11)==l and cell(22)==0x81b2 and
          cell(0)==0xc721 and cell(2)==0xabef and cell(23)==0xf111,'live Cells')
   prefix();assert(not H.tab or reads==2,'two real indexed loads')
   emu.log(string.format('ROW %d %d %d %d %d %d %d %d %d %d %d %d',k,n,t-start,cut-start,t-cut,
                        optime,enter_sp-min_sp,peak,crossings,branch_cross,bit,subtract))
   active=false
   if H.use then waiting=true else done() end
  end
 end
 if H.use and pc==H.use then
  assert(waiting and cell(13)==n and cell(2)==0xabef,'handoff entry')
 end
 if H.use and pc==H.usedone then
  local c=(n==l) and 0xef or ((n>l) and n+31 or n)
  assert(waiting and cell(2)==0xab00+c and cell(23)==n and cell(13)==n and
         cell(10)==k and cell(24)==y and cell(11)==l,'handoff output / committed state')
  prefix();waiting=false;emu.log(string.format('USE %d %d %d %d %d',k,y,l,n,c));done()
 end
end,emu.callbackType.exec,0x8000,0xfff9,mem)
