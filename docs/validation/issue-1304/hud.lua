-- The first eight in-range OAM entries are selected on each scanline.
-- Sprite transparency does not remove an entry from this selection.
local function scanline(y)
 local selected={}
 local count=0
 for i=0,19 do
  local sy=oldOAM[4*i]+1
  if sy<=y and y<sy+8 then
   count=count+1
   if count<=8 then selected[#selected+1]=i end
  end
 end
 return selected,count
end
for y=0,239 do
 local selected,count=scanline(y)
 scanMax=math.max(scanMax,count)
 if count>8 then overflowLines=overflowLines+1 end
 if y>=224 and y<=231 then
  for i=0,12 do
   local sy=oldOAM[4*i]+1
   if sy<=y and y<sy+8 then hudOverlap=hudOverlap+1 end
  end
 end
 if mode~='height' then
  assert(count<=8,'natural sprite scanline overflow '..y..'/'..count)
 end
end
-- Check all crop-visible HUD pixels against independently decoded CHR and
-- OAM priority, including game sprites when the height fixture overlaps.
local signature=table.concat({oldOAM[53],oldOAM[57],oldOAM[61],oldOAM[65],oldOAM[69],oldOAM[73],oldOAM[77],oldX//128},':')
if mode=='height' or not observed[signature] then
 observed[signature]=true
 for y=224,231 do
  local selected,count=scanline(y)
  for x=0,255 do
   local cv=0
   for _,i in ipairs(selected) do
    local v=spritebit(i,x,y)
    if v>0 then cv=v;break end
   end
   local rgb=emu.getPixel(x,y)
   if colors[pal[cv+1]]==nil then
    assert(cv>0 and not inverse[rgb],'unknown glyph color collides with background')
    colors[pal[cv+1]]=rgb;inverse[rgb]=pal[cv+1]
   end
   eq(rgb,colors[pal[cv+1]],'crop HUD pixel')
   if cv~=0 then hudPixels=hudPixels+1 end
  end
 end
end
