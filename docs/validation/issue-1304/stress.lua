-- Deliberately overlap thirteen game sprites and seven HUD sprites.
local M=emu.memType
local colors={}
local pal={15,1,33,48}
local function chrbit(tile,x,y)
 local a=16*tile+y
 return ((emu.read(a,M.nesChrRom)>>(7-x))&1)+2*((emu.read(a+8,M.nesChrRom)>>(7-x))&1)
end
local function bit(i,x,y)
 local o=4*i
 local sy=emu.read(o,M.nesSpriteRam)+1
 local sx=emu.read(o+3,M.nesSpriteRam)
 if x<sx or x>=sx+8 or y<sy or y>=sy+8 then return 0 end
 return chrbit(emu.read(o+1,M.nesSpriteRam),x-sx,y-sy)
end
local frames=0
emu.addEventCallback(function()
 if emu.read(0x600,M.nesInternalRam)~=77 then return end
 frames=frames+1
 if frames~=4 then return end
 for y=0,31 do for x=0,255 do
  local tile=1+tonumber(rows[1+y//16]:sub(1+x//16,1+x//16))
  local k=pal[1+chrbit(tile,x%8,y%8)]
  local rgb=emu.getPixel(x,y)
  assert(colors[k]==nil or colors[k]==rgb,'background palette')
  colors[k]=rgb
 end end
 local max,overflow,hudSelected,inkPixels=0,0,0,0
 if legal then
  for y=207,214 do
   local n=0
   for i=0,19 do
    local sy=emu.read(4*i,M.nesSpriteRam)+1
    if sy<=y and y<sy+8 then n=n+1 end
   end
   assert(n==2,'legal boundary occupancy')
  end
 end
 for y=224,231 do
  local selected={};local n=0
  for i=0,19 do
   local sy=emu.read(4*i,M.nesSpriteRam)+1
   if sy<=y and y<sy+8 then
    n=n+1
    if n<=8 then selected[#selected+1]=i;if i>=13 then hudSelected=hudSelected+1 end end
   end
  end
  max=math.max(max,n);if n>8 then overflow=overflow+1 end
  assert(n==((legal or y==231) and 7 or 20),'in-range sprite count')
  for x=0,255 do
   local v=0
   for _,i in ipairs(selected) do v=bit(i,x,y);if v~=0 then break end end
   local rgb=emu.getPixel(x,y)
   if colors[pal[v+1]]==nil then colors[pal[v+1]]=rgb end
   assert(rgb==colors[pal[v+1]],('priority pixel %d,%d'):format(x,y))
   if v~=0 then inkPixels=inkPixels+1 end
  end
 end
 if legal then
  assert(max==7 and overflow==0 and hudSelected==56 and inkPixels>0)
 else
  assert(max==20 and overflow==7 and hudSelected==7 and inkPixels>0)
 end
 emu.log(('STRESS max=%d overflowLines=%d hudSelected=%d ink=%d'):format(max,overflow,hudSelected,inkPixels))
 emu.log('VTLXX_HUD_STRESS_COMPLETE')
end,emu.eventType.endFrame)
