local M=emu.memType
local function rd(a) return emu.read(a,M.nesMemory) end
local function word(i) return rd(0x300+i)+256*rd(0x400+i) end
local function hook(a,f) emu.addMemoryCallback(f,emu.callbackType.write,a,a,emu.cpuType.nes,M.nesMemory) end
local function eq(a,b,t) assert(a==b,('%s got=%s expected=%s'):format(t,a,b)) end
local n,swaps,last,transfers,dmas,delay,freeze,height=0,0,0,0,0,0,false,0
local seen={}
local function sc(c)
 local s=emu.getState()
 eq(s['ppu.tmpVideoRamAddr'],1024*(c//256)+(c%256)//8,'scroll NT')
 eq(s['ppu.xScroll'],c%8,'fine X');eq(s['ppu.writeToggle'],false,'latch')
end
local function scanNt(c)
 local l=math.max(0,math.min(14,(c//16)-7))
 for i=0,2047 do
  local p=i%1024;local slot=16*(i//1024)+(p%32)//2
  local x=l+(slot-l)%32
  local want=p<896 and 1+tonumber(rows[1+p//64]:sub(x+1,x+1)) or 0
  eq(emu.read(i,M.nesNametableRam),want,'tile/attr '..i)
 end
 return l
end
local oam={}
local function view(c,hold)
 sc(c);local l=scanNt(c)
 eq(word(64),c,'committed camera');eq(word(65),l,'committed window')
 for i=0,255 do
  local a=emu.read(i,M.nesSpriteRam)
  if hold then eq(a,oam[i],'old DMA OAM') else oam[i]=a end
 end
 for i=13,19 do
  eq(oam[4*i],223,'HUD Y');eq(oam[4*i+3],({16,24,32,40,48,80,104})[i-12],'HUD X')
 end
 return l
end
hook(0x2007,function() transfers=transfers+1 end)
hook(0x4014,function(_,v) eq(v,2,'DMA source');dmas=dmas+1 end)
hook(0x610,function(_,v) if freeze and v==1 then view(127,true);delay=delay+1 end end)
hook(0x600,function(_,v)
 if v==1 or v==4 then
  local c=n<=480 and n or 960-n
  local l=view(c,false)
  eq(word(66),c,'candidate camera');eq(word(67),l,'candidate L');eq(dmas,1,'one DMA')
  if n>0 then eq(transfers,l~=last and 60 or 0,'optional column transfer');if l~=last then swaps=swaps+1 end end
  last=l;dmas=0;transfers=0;n=n+1
 elseif v==2 then view(127,true);freeze=true
 elseif v==3 then freeze=false;eq(delay,6,'old-display NMIs');view(127,true)
 elseif v>=5 and v<=7 then height=v
 elseif v==8 then height=0;eq(n,961,'publications');eq(swaps,28,'exchanges')
  assert(seen[5] and seen[6] and seen[7]);emu.log(('961 publications, 28 column exchanges, %d retained NMIs; sprite occupancy 8/9/20'):format(delay))
  emu.log('G4D_SWEEP_COMPLETE')
 end
end)
emu.addEventCallback(function()
 if height==0 or seen[height] then return end
 local pal={0,0x002a88,0x64b0ff,0xfffeff};local hits=0;local over=0;local hud=0
 for y=224,231 do
  local s={};local count=0
  for i=0,63 do
   local sy=emu.read(4*i,M.nesSpriteRam)+1
   if sy<=y and y<sy+8 then
    count=count+1
    if count<=8 then s[#s+1]={sy,emu.read(4*i+3,M.nesSpriteRam),emu.read(4*i+1,M.nesSpriteRam)};if i>=13 then hud=hud+1 end end
   end
  end
  eq(count,y==231 and 7 or ({[5]=8,[6]=9,[7]=20})[height],'occupancy')
  if count>8 then over=over+1 end
  for x=0,255 do
   local v=0
   for _,o in ipairs(s) do if x>=o[2] and x<o[2]+8 then
    local a=16*o[3]+y-o[1];local b=7-x+o[2]
    v=((emu.read(a,M.nesChrRom)>>b)&1)+2*((emu.read(a+8,M.nesChrRom)>>b)&1)
    if v~=0 then break end
   end end
   eq(emu.getPixel(x,y)&0xffffff,pal[v+1],'first-eight pixel')
   if v>0 then hits=hits+1 end
  end
 end
 eq(over,height==5 and 0 or 7,'overflow lines');eq(hud,({[5]=56,[6]=49,[7]=7})[height],'selected HUD rows')
 assert(hits>0);seen[height]=true
end,emu.eventType.endFrame)
