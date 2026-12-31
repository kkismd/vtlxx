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
