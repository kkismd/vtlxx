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
local names={'a','b','select','start','up','down','left','right'}
local rgb={0,0x002a88,0x64b0ff,0xfffeff}
local hcolumns={ [2]=1,[3]=2,[4]=3,[5]=4,[6]=5,[10]=6,[13]=7 }
local function index(t,x,y)
 local a=16*t+(y%8);local bit=7-(x%8)
 return ((chr[a]>>bit)&1)+2*((chr[a+8]>>bit)&1)
end
-- Precompute expected archived world rows once (the map never changes).
local world={}
for y=16,239 do
 local r={}
 for x=0,735 do
  local t=1+tonumber(rows[(y-16)//16+1]:sub(x//16+1,x//16+1))
  r[x]=rgb[1+index(t,x,y)]
 end
 world[y]=r
end
-- First 8 evaluation hits include transparent rows of the marker. Palette 1
-- index 1 is an opaque visually black guard. Its index, not color, hides marker.
local function pixels(c,o,all,hud)
 local screen=emu.getScreenBuffer();local spritesExpected={}
 for i=0,63 do
  local k=4*i;local sy=hex(o,k)+1
  if sy<240 then spritesExpected[#spritesExpected+1]={sy,hex(o,k+1),hex(o,k+2),hex(o,k+3)} end
 end
 for y=0,239 do
  local overlay={};local chosen=0
  for _,q in ipairs(spritesExpected) do
   if y>=q[1] and y<q[1]+8 then
    chosen=chosen+1
    if chosen>8 then break end
    for x=q[4],math.min(q[4]+7,255) do
     if overlay[x]==nil then
      local v=index(q[2],x-q[4],y-q[1])
      if v~=0 then
       local opaque=false
       if y>=8 and y<16 then opaque=index(hud[hcolumns[x//8]] or guardtile,x,y)~=0 end
       if q[3]&32==0 or not opaque then overlay[x]=rgb[v+1] end
      end
     end
    end
   end
  end
  local wr=world[y];local base=y*256+1
  for x=0,255 do
   local color=overlay[x]
   if color==nil then
    if y<8 then color=0 elseif y<16 then
     local v=index(hud[hcolumns[x//8]] or guardtile,x,y)
     color=v==1 and 0 or rgb[v+1]
    else color=wr[x+c] end
   end
   local pixel=screen[base+x]&0xffffff
   if pixel~=color then eq(pixel,color,('display pixel %d,%d camera=%d'):format(x,y,c)) end
  end
 end
end
local function view(c,o,shadow,hud)
 local l=math.max(0,math.min(14,c//16-7))
 for i=0,2047 do
  local p=i%1024;local slot=i//1024*16+(p%32)//2;local wx=l+(slot-l)%32
  local want=0
  if p>=32 and p<64 then
   want=i<1024 and (hud[hcolumns[p%32]] or guardtile) or guardtile
  elseif p>=64 and p<960 then
   want=1+tonumber(rows[1+(p-64)//64]:sub(wx+1,wx+1))
  elseif p>=960 and p<968 then want=5 end
  eq(emu.read(i,M.nesNametableRam),want,'CIRAM tile or attribute '..i)
 end
 for i=0,255 do
  local b=hex(o,i)
  if shadow then eq(rd(512+i),b,'shadow OAM '..i) end
  eq(emu.read(i,M.nesSpriteRam),b&(i%4==2 and 0xe3 or 255),'hardware OAM '..i)
 end
 return l
end
