-- Isolated artificial fault run. Candidate ROM untouched. CPU-side controller boot
-- gets through title normally; after play begins stage a fixed committed camera.
local M=emu.memType
local out=assert(io.open(os.getenv("TRACE"),"w"))
local function log(...) local a={...}; for i,x in ipairs(a) do a[i]=tostring(x) end; out:write(table.concat(a,","),"\n") end
local function hook(t,a,b,f) emu.addMemoryCallback(f,emu.callbackType[t],a,b,emu.cpuType.nes,M.nesMemory) end
local function rd(a,m) return emu.read(a,m or M.nesInternalRam) end
local function wr(a,v,m) emu.write(a,v,m or M.nesInternalRam) end
local reqmask=0;local running=false;local serial=0;local fault='normal'
local tests={'missing','transparent','clip','spriteoff','front'}
local q,split,notify=0,0,0;local entry=0;local firstHit=0;local gotSet=0;local hitCount=0;local clearCount=0;local prevFlag=-1
local function slot(i,v) wr(512+i,v);wr(i,v,M.nesSpriteRam) end
emu.addEventCallback(function()
 local f=emu.getState()['ppu.frameCount']
 emu.setInput({start=reqmask~=0x1e and f%12>=6,right=true},0)
end,emu.eventType.inputPolled)
hook('write',0x2001,0x2001,function(a,v) if not running then reqmask=v end end)
hook('exec',0x8120,0x8120,function()
 running=false
 if rd(0x3b6)~=1 or rd(0x3b7)~=0 or serial>=31 then return end
 serial=serial+1
 local k=(serial-1)%6;local j=1+((serial-1)//6)
 fault=(k==1 or k==4) and tests[j] or 'normal'
 local heavy=serial%2
 wr(0x386,heavy);wr(0x38c,1);wr(0x3ac,1)
 wr(0x38b,128);wr(0x38a,25); wr(0x3b4,25);wr(0x3b5,128)
 wr(0x38e,36);wr(0x38f,66)
 for i=0,27 do wr(0x390+i,i%2+1) end
 local mask=(fault=='clip' and 0x18 or fault=='spriteoff' and 0x0e or 0x1e)
 slot(0,fault=='missing' and 255 or 14);slot(1,15)
 slot(2,fault=='front' and 0 or 32)
 slot(3,({early=8,late=210,clip=0})[fault] or 64)
 running=true;q=0;split=0;notify=0;entry=emu.getState()['cpu.cycleCount'];firstHit=0;gotSet=0;hitCount=0;clearCount=0;prevFlag=-1;wr(0x2001,mask,M.nesMemory)
 log('CASE',serial,fault,heavy,mask)
end)
hook('read',0x2002,0x2002,function(a,v)
 if not running then return end
 local s=emu.getState()
 -- Mesen callback PC follows LDA absolute; all four wait read sites come
 -- from disassembly of this exact formal PRG, and the initial latch reset is excluded.
 local pc=s['cpu.pc']
 if pc==0x997d or pc==0x9992 then clearCount=clearCount+1;if prevFlag==-1 then prevFlag=v&64 end end
 if pc==0x999c or pc==0x99b1 then
  hitCount=hitCount+1;if hitCount==1 then firstHit=s['cpu.cycleCount']-entry end
  if v&64~=0 then gotSet=gotSet+1 end
 end
 if s['ppu.scanline']==15 then
  q=q+1
  local x=rd(3,M.nesSpriteRam);local tile=rd(32+(x//8),M.nesNametableRam)
  local idx=((rd(16*tile+7,M.nesChrRom)>>(7-(x%8)))&1)+2*((rd(16*tile+15,M.nesChrRom)>>(7-(x%8)))&1)
  log('Q',serial,q,s['ppu.cycle'],v&64,x,tile,idx,rd(0,M.nesSpriteRam),rd(2,M.nesSpriteRam))
 end
end)
hook('write',0x2000,0x2005,function(a,v)
 if not running or (a~=0x2005 and a~=0x2000) then return end
 local s=emu.getState()
 if s['ppu.scanline']>=241 and a==0x2005 then
  -- Only after the final previous PPUDATA. Use untouched tile 0 for true index 0;
  -- changing the palette colour would not make the background transparent.
  wr(0x28,fault=='transparent' and 0 or 45,M.nesNametableRam)
 elseif s['ppu.scanline']==15 then split=split+1;log('W',serial,a,v,s['ppu.cycle']) end
end)
hook('write',1,1,function(a,v) if running and v==1 then notify=notify+1 end end)
hook('exec',0x814e,0x814e,function()
 if not running then return end
 log('DONE',serial,q,split,notify,clearCount,hitCount,gotSet,firstHit,emu.getState()['cpu.cycleCount']-entry+6,prevFlag);running=false;out:flush()
end)
emu.addEventCallback(function()
 if serial>0 then
 local b=emu.getScreenBuffer();log('PIX',serial,('%06x'):format(b[15*256+65]&0xffffff))
 local row={};for x=8,255 do row[#row+1]=('%06x'):format(b[17*256+x+1]&0xffffff) end;log('WORLDRGB',serial,table.concat(row))
 end
end,emu.eventType.endFrame)
