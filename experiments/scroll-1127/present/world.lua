-- Oracle uses world coordinates, independent of E1's lookup tables and source operands.
local M=emu.memType
local function rd(a) return emu.read(a,M.nesMemory) end
local function rr(c) return rd(L.spbase+2*(c:byte()-65))+256*rd(L.spbase+2*(c:byte()-65)+1) end
local function clamp(v,a,b) return math.max(a,math.min(b,v)) end
local function left(x) return clamp(x//16-7,0,32) end
local function ident(c,r) return (3*c+5*r+3*(c//16)+(c*r)%7)%16 end
local function palette(c,r) local i=ident(c,r);return (i~(i//4))&3 end
local function tile(c,y,k) return 1+((4*ident(c,y//2)+2*k+y%2)*13)%64 end
local function worldcol(l,p) return l+(p-l)%32 end
local function attr(l,nt,row,col)
 local n=0
 for y=0,1 do for x=0,1 do
  if row*2+y<15 then n=n|(palette(worldcol(l,16*nt+2*col+x),2*row+y)<<(4*y+2*x)) end
 end end
 return n
end
local cache={}
local function image(l)
 if cache[l] then return cache[l] end
 local t={}
 for n=0,1 do
  for y=0,29 do for k=0,31 do
   local c=worldcol(l,n*16+k//2)
   t[1024*n+32*y+k]=tile(c,y,k%2)
  end end
  for r=0,7 do for j=0,7 do t[1024*n+960+8*r+j]=attr(l,n,r,j) end end
 end
 cache[l]=t;return t
end
local function checknt(l,partial)
 local w=image(l)
 for i=0,2047 do
  local v=w[i]
  if partial and i<960 and i%32==0 then v=tile(32,i//32,0) end
  assert(emu.read(i,M.nesNametableRam)==v,'NT at '..i..' L='..l)
 end
end
local function mirrors(l)
 for _,q in ipairs({0,1,0x20,0x7f,0x1d7,0x3c0,0x3f8}) do
  for nt=0,1 do
   local a=0x2000+1024*nt+q;local w=image(l)[1024*nt+q]
   assert(emu.read(a,M.nesPpuMemory)==w and emu.read(a+0x800,M.nesPpuMemory)==w,'vertical mirror')
  end
 end
end
local function shadow(l)
 for i=0,127 do
  assert(rd(0x700+i)==image(l)[1024*(i//64)+960+i%64],'attribute shadow '..i)
 end
end
local pal={15,1,17,33,15,6,22,38,15,9,25,41,15,12,28,44}
local function checkpal()
 for i=0,31 do
  local j=(i>=16 and i%4==0) and i-16 or i
  assert(emu.read(j,M.nesPaletteRam)==pal[1+i%16] and emu.read(0x3f00+i,M.nesPpuMemory)==pal[1+i%16],'palette '..i)
 end
end
local function oamb(i,x)
 return i==0 and 95 or i==1 and 65 or i==2 and 0 or i==3 and 32+x%64 or 255
end
local function oam(x)
 for i=0,255 do
  assert(emu.read(i,M.nesSpriteRam)==(oamb(i,x)&(i%4==2 and 0xe3 or 255)),'real OAM '..i)
 end
end
local function stage(c,x)
 local m=c%16;local nt=(c%32)//16;local base=0x2000+nt*0x400
 for y=0,29 do
  assert(rd(0x660+y)==tile(c,y,0) and rd(0x680+y)==tile(c,y,1),'stage tile')
  assert(rd(0x6a0+y//2)==palette(c,y//2),'stage palette')
 end
 for r=0,7 do
  assert(rd(0x6b0+r)==attr(left(x),nt,r,m//2) and rd(0x6c0+r)==192+8*r+m//2,'stage attr')
 end
 for i,v in ipairs({base>>8,2*m,base>>8,2*m+1,(base>>8)+3,128+(x//256)%2,x%256}) do
  assert(rd(0x6cf+i)==v,'stage header '..i)
 end
end
local transitions=0
for x=0,768 do for d=-2,2 do
 local k=clamp(x+d,0,768);local l,n=left(x),left(k);assert(math.abs(n-l)<=1)
 if l~=n then
  local old=l<n and l or l+31;local new=l<n and n+31 or n
  assert(old%32==new%32)
  for _,z in ipairs({x,k}) do for _,c in ipairs({old,new}) do
   assert(c<z//16 or c>(z+255)//16)
  end end
 end
 transitions=transitions+1
end end
assert(transitions==3845)

