-- Prefix supplied by probe_ug05_display.py: external oracles, mode and source-derived PC.
local M=emu.memType
local function rd(a) return emu.read(a,M.nesInternalRam) end
local function now() return emu.getState()['cpu.cycleCount'] end
local function frame() return emu.getState()['ppu.frameCount'] end
local function eq(a,b,msg)
 if a~=b then error(('%s: got %s, expected %s'):format(msg,a,b)) end
end
local function hook(t,a,b,f) emu.addMemoryCallback(f,emu.callbackType[t],a,b,emu.cpuType.nes,M.nesMemory) end
local function hex(s,k) return tonumber(s:sub(2*k+1,2*k+2),16) end
local chr={}
for i=0,8191 do chr[i]=emu.read(i,M.nesChrRom) end
local function pixbyte(c,y,x)
 if y>=224 then return 0 end
 local t=1+tonumber(rows[y//16+1]:sub((c+x)//16+1,(c+x)//16+1))
 local i=t*16+y%8; local bit=7-(x+c)%8
 return ((chr[i]>>bit)&1)+2*((chr[i+8]>>bit)&1)
end
local rgb={0,0x002a88,0x64b0ff,0xfffeff}
local names={'a','b','select','start','up','down','left','right'}
local n=0;local pending=false;local enabled=false;local inNmi=false
local held,delay=0,0
local history={};local pictured={};local lastOam=nil;local lastC=0
local writes,swaps,dmas,lastL=0,0,0,0
local nstart,lastio,boot,initdma=0,0,0,0
local prevF,gameCost,fore,tickstart=nil,0,0,0
local minBlank,minSP=99999,255
local consumed=nil;local foregroundStart=0;local nmiReads=0
local function pixels(c,o,all,occ)
 local drawn=0;local hudrows=0;local screen=emu.getScreenBuffer()
 for y=all and 0 or 224,all and 239 or 231 do
  local selected={};local count=0
  for i=0,63 do
   local k=4*i;local sy=hex(o,k)+1
   if sy<=y and y<sy+8 then
    count=count+1
    if count<=8 then
     if i>=13 then hudrows=hudrows+1 end
     selected[#selected+1]={sy,hex(o,k+1),hex(o,k+3)}
    end
   end
  end
  if occ and y>=224 and y<=231 then eq(count,y==231 and 7 or occ,'injected scanline occupancy') end
  for x=0,255 do
   local v=pixbyte(c,y,x)
   for _,q in ipairs(selected) do
    if q[3]<=x and x<q[3]+8 then
     local a=16*q[2]+y-q[1];local b=7-x+q[3]
     local fg=((chr[a]>>b)&1)+2*((chr[a+8]>>b)&1)
     if fg~=0 then v=fg;drawn=drawn+1;break end
    end
   end
   local pixel=screen[1+y*256+x]&0xffffff
   if pixel~=rgb[v+1] then eq(pixel,rgb[v+1],'display pixel '..x..','..y) end
  end
 end
 if occ then eq(hudrows,({[8]=56,[9]=49,[20]=7})[occ],'selected HUD rows') end
 return drawn
end
local function view(c,o,shadow)
 local l=math.max(0,math.min(14,c//16-7))
 for i=0,2047 do
  local p=i%1024;local slot=i//1024*16+(p%32)//2;local wx=l+(slot-l)%32
  local want=p<896 and 1+tonumber(rows[1+p//64]:sub(wx+1,wx+1)) or 0
  eq(emu.read(i,M.nesNametableRam),want,'CIRAM tile or attribute '..i)
 end
 for i=0,255 do
  local b=hex(o,i)
  if shadow then eq(rd(512+i),b,'shadow OAM '..i) end
  eq(emu.read(i,M.nesSpriteRam),b&(i%4==2 and 0xe3 or 255),'hardware OAM '..i)
 end
 local s=emu.getState()
 eq(s['ppu.tmpVideoRamAddr'],1024*(c//256)+(c%256)//8,'nametable/coarse scroll')
 eq(s['ppu.xScroll'],c%8,'fine scroll');eq(s['ppu.writeToggle'],false,'scroll latch')
 eq(s['ppu.control.verticalWrite'],false,'restore horizontal increment')
 return l
end
emu.addEventCallback(function()
 local pad=(pads and pads[math.min(#pads,n+(pending and 2 or 1))]) or 0
 local v={}; for i,k in ipairs(names) do v[k]=(pad & (1<<(i-1)))~=0 end
 emu.setInput(v,0)
end,emu.eventType.inputPolled)
hook('exec',0x8120,0x8120,function() nstart=now();inNmi=true;nmiReads=0 end)
hook('exec',0x814e,0x814e,function()
 if consumed then
  local z=emu.getState()
  local int=prevF and frame()-prevF or 1; prevF=frame()
  if natural then eq(int,1,'natural interval') end
  if natural then
   history[#history+1]={gameCost,fore,fore-gameCost,lastio-nstart,now()-nstart+6,int}
  else
   history[#history+1]={lastio-nstart,now()-nstart+6,int}
  end
  consumed=nil
 elseif delay==1 then
  eq(writes,0,'held VRAM');eq(dmas,0,'held DMA')
  view(lastC,lastOam,false);held=held+1
 end
 inNmi=false
end)
hook('read',0x4016,0x4016,function() nmiReads=nmiReads+1 end)
hook('write',0x387,0x387,function(_,v)
 if inNmi then eq(nmiReads,8,'serial reads');if natural then
  eq(v,pads[math.min(#pads,n+(pending and 2 or 1))],'pad bit order') end end
end)
hook('write',0x2000,0x2000,function(_,v)
 if not enabled and v==128 then
  boot=now();enabled=true;eq(initdma,1,'startup DMA')
  for i=0,31 do eq(emu.read(0x3f00+i,M.nesPpuMemory),({15,1,33,48})[1+i%4],'palette') end
  lastOam=initial;view(0,initial,true);writes=0
 end
end)
hook('write',0x2005,0x2007,function(a)
 if not enabled then return end
 assert(inNmi and pending,'unpublished PPU write')
 local z=emu.getState();local y,d=z['ppu.scanline'],z['ppu.cycle']
 assert(y>=241 and y<=260,'outside VBlank')
 lastio=now();minBlank=math.min(minBlank,((261-y)*341+1-d)//3)
 if a==0x2007 then writes=writes+1 end
end)
hook('write',0x4014,0x4014,function(_,v)
 eq(v,2,'DMA page')
 if not enabled then initdma=initdma+1;return end
 assert(inNmi and pending,'unpublished DMA');dmas=dmas+1
end)
hook('write',0x100,0x1ff,function(a) minSP=math.min(minSP,a-256-1) end)
if natural then
 hook('exec',tickpc-6,tickpc-6,function() foregroundStart=now() end)
 hook('exec',tickpc,tickpc,function() tickstart=now() end)
 hook('exec',tickpc+3,tickpc+3,function() gameCost=now()-tickstart end)
end
local function valid(r)
 local c=r[1];local o=r[2]
 if natural then
  for _,b in ipairs({{0x306,r[3]},{0x348,r[4]}}) do
   for i=0,#b[2]//2-1 do eq(rd(b[1]+i),hex(b[2],i),'game state '..i) end
  end
 end
 local l=view(c,o,true)
 eq(rd(0x388),l,'committed window');eq(rd(0x38a),c%256,'scroll payload')
 eq(writes,l==lastL and 0 or 60,'column writes');eq(dmas,1,'exactly one DMA')
 if l~=lastL then swaps=swaps+1 end
 lastL=l;lastC=c;lastOam=o;dmas=0;writes=0
end
hook('write',0x386,0x386,function(_,v)
 if not enabled then return end
 if v==1 then
  assert(not pending and not inNmi,'payload overwrite')
  assert(delay~=1,'premature publication')
  pending=true;fore=now()-foregroundStart
 else
  assert(pending and inNmi,'consume without ready');n=n+1
  assert(records[n],'extra publication');valid(records[n]);pending=false;consumed=n
 end
end)
-- The frame which has just been drawn used the last committed payload.
emu.addEventCallback(function()
 if not enabled or not lastOam then return end
 if selected[n] and not pictured[n] then
  pixels(lastC,lastOam,true,occupation and occupation[n]);pictured[n]=true
 end
 if delay==1 then pixels(lastC,lastOam,true,nil) end
end,emu.eventType.endFrame)
if marker then hook('write',marker,marker,function(_,v)
 if v==1 then assert(not pending);delay=1;held=0
 elseif v==2 then delay=0;eq(held,6,'retained NMIs') end
end) end
local reported=false
emu.addEventCallback(function()
 if reported or n~=#records or #history<n then return end
 reported=true
 eq(n,#records,'completed publications')
 for i in pairs(selected) do assert(pictured[i],'missing screen '..i) end
 if not natural then eq(swaps,28,'sweep exchanges');eq(held,6,'held NMIs') end
 local out={}
 for k=1,#history[1] do
  local a={};for _,r in ipairs(history) do a[#a+1]=r[k] end;table.sort(a)
  out[#out+1]=('%d/%d/%d'):format(a[1],a[1+#a//2],a[#a])
 end
 emu.log(('PASS %s %d publications, %d swaps, %d margin, min SP %02X, boot %d cycles, min/upper-median/max (natural: game, foreground, non-game; both: NMI last PPU, full NMI incl RTI, frames): %s'):format(label,n,swaps,minBlank,minSP,boot,table.concat(out,' ')))
end,emu.eventType.endFrame)
