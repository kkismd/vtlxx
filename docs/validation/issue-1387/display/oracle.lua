-- Literal expected terrain/CHR and expected OAM derived in Python, not candidate state.
local M=emu.memType
local function rd(a) return emu.read(a,M.nesInternalRam) end
local function now() return emu.getState()['cpu.cycleCount'] end
local function frame() return emu.getState()['ppu.frameCount'] end
local function eq(a,b,msg)
 if a~=b then error(('%s: got %s, expected %s'):format(msg,tostring(a),tostring(b))) end
end
local function hook(t,a,b,f) emu.addMemoryCallback(f,emu.callbackType[t],a,b,emu.cpuType.nes,M.nesMemory) end
local function hex(s,k) return tonumber(s:sub(2*k+1,2*k+2),16) end
local chr={}
for i=0,8191 do chr[i]=hex(expectedChr,i);eq(emu.read(i,M.nesChrRom),chr[i],'CHR byte '..i) end
local rgb={[0]=0,[1]=0x002a88,[2]=0x64b0ff,[3]=0xfffeff}
local hudrgb={[0]=0,[1]=0,[2]=0x64b0ff,[3]=0xfffeff}
local names={'a','b','select','start','up','down','left','right'}
local hudColumns={[2]=1,[3]=2,[4]=3,[5]=4,[6]=5,[10]=6,[13]=7}
local function tilepix(t,y,x)
 local a=t*16+y%8;local sh=7-x%8
 return ((chr[a]>>sh)&1)+2*((chr[a+8]>>sh)&1)
end
local function background(c,h,y,x)
 if y<8 then return 0,0 end
 if y<16 then
  local tile=hudColumns[x//8] and h[hudColumns[x//8]] or 45
  local v=tilepix(tile,y,x); return v,hudrgb[v]
 end
 local tile=1+tonumber(rows[(y-16)//16+1]:sub((c+x)//16+1,(c+x)//16+1))
 local v=tilepix(tile,y,x+c);return v,rgb[v]
end
local function pixels(c,o,h,allu,filename)
 local screen=emu.getScreenBuffer()
 local emitted=0
 for y=0,allu and 239 or 23 do
  local selected={}
  for i=0,63 do
   local k=4*i;local sy=hex(o,k)
   -- 0xff is hidden, as is any top-left outside rect. Do not wrap Y=255 to zero.
   if sy~=255 and sy+1<=y and y<sy+9 then
    selected[#selected+1]={sy+1,hex(o,k+1),hex(o,k+2),hex(o,k+3),i}
    if #selected==8 then break end
   end
  end
  for x=0,255 do
   local bg,colour=background(c,h,y,x)
   for _,q in ipairs(selected) do
    if q[4]<=x and x<q[4]+8 then
     local fg=tilepix(q[2],y-q[1],x-q[4])
     if fg~=0 then
      if (q[3]&32)==0 or bg==0 then colour=rgb[fg] end
      break
     end
    end
   end
   eq(screen[1+y*256+x]&0xffffff,colour,'display pixel '..x..','..y..' camera '..c)
   emitted=emitted+1
  end
 end
 if filename then
  local f=assert(io.open(filename,'wb'))
  for i=1,61440 do local p=screen[i];f:write(string.char(p>>16&255,p>>8&255,p&255)) end
  f:close()
 end
 return emitted
end
local function view(c,o,h,shadow)
 local l=math.max(0,math.min(14,c//16-7))
 for i=0,2047 do
  local p=i%1024;local slot=i//1024*16+(p%32)//2;local wx=l+(slot-l)%32
  local expected=0
  if p>=960 and p<968 then expected=5
  elseif p>=32 and p<64 then
   expected=45
   if i<1024 and hudColumns[p%32] then expected=h[hudColumns[p%32]] end
  elseif p>=64 and p<960 then expected=1+tonumber(rows[(p-64)//64+1]:sub(wx+1,wx+1)) end
  eq(emu.read(i,M.nesNametableRam),expected,'CIRAM '..i)
 end
 for i=0,31 do
  local p=({15,1,33,48})[1+i%4]
  if i==5 then p=15 end
  eq(emu.read(0x3f00+i,M.nesPpuMemory),p,'palette byte '..i)
 end
 for i=0,255 do
  local b=hex(o,i)
  if shadow then eq(rd(512+i),b,'shadow OAM '..i) end
  eq(emu.read(i,M.nesSpriteRam),b&(i%4==2 and 0xe3 or 255),'hardware OAM '..i)
 end
 local s=emu.getState()
 eq(s['ppu.tmpVideoRamAddr'],1024*(c//256)+(c%256)//8,'nametable/coarse scroll')
 eq(s['ppu.xScroll'],c%8,'fine scroll')
 eq(s['ppu.writeToggle'],false,'scroll latch')
 eq(s['ppu.control.verticalWrite'],false,'restore horizontal increment')
 return l
end
