-- MAIN and NMI have fixture-local fixed segments in fixture.cfg.
local n, prev, current = 0, nil, nil
local function state()
 local s=emu.getState()
 return s['ppu.frameCount'],s['ppu.scanline'],s['ppu.cycle']
end
local function safe(f, frame, sl, dot)
 return f == frame and sl >= 242 and sl <= 260
end
local function finish()
 assert(current and current.dma and current.count==256, 'missing DMA')
 assert(current.phase==3, 'missing PPU transfer')
 assert(current.returned, 'missing main return')
 for i=0,255 do
  local expected=i
  if i%4==2 then expected=i & 0xe3 end
  assert(emu.read(i,emu.memType.nesSpriteRam)==expected,'OAM mismatch at '..i)
 end
 assert(emu.read(0,emu.memType.nesNametableRam)==1,'VRAM mismatch')
end
emu.addMemoryCallback(function()
 local f=state()
 if current then finish() end
 if prev then assert(f==prev+1,'NMI period') end
 prev=f; n=n+1
 current={frame=f,count=0,phase=0,returned=false,dma=false}
end,emu.callbackType.exec,0x8200)
emu.addMemoryCallback(function()
 if current then current.returned=true end
end,emu.callbackType.exec,0x8100)
emu.addMemoryCallback(function(a,v)
 if not current then return end
 local f,sl,d=state()
 if a==0x4014 then
  assert(not current.dma and v==2,'DMA page or duplicate')
  -- The NMI begins on scanline 241; its DMA request is safely after dot 1.
  assert(f==current.frame and ((sl==241 and d>1) or (sl>=242 and sl<=260)), 'DMA start outside VBlank')
  current.dma=true
 elseif a==0x2004 and current.dma then
  assert(current.count<256 and v==current.count,'DMA content/order')
  current.count=current.count+1
  if current.count==256 then assert(safe(f,current.frame,sl,d),'DMA end outside VBlank') end
 elseif a==0x2006 and current.dma and current.count==256 then
  current.phase=current.phase+1
  assert((current.phase==1 and v==0x20) or (current.phase==2 and v==0),'PPU address sequence')
 elseif a==0x2007 and current.dma and current.count==256 then
  assert(current.phase==2 and v==1 and safe(f,current.frame,sl,d),'PPU transfer outside VBlank or wrong value')
  current.phase=3
 end
end,emu.callbackType.write,0x2000,0x4014,emu.memType.nesMemory)
local frames=0
emu.addEventCallback(function()
 frames=frames+1
 if frames==11 then
  assert(n==8 and prev==11,'missing NMI in observation window n='..n..' prev='..tostring(prev))
  finish()
  assert(emu.read(0,emu.memType.nesPaletteRam)==15 and emu.read(1,emu.memType.nesPaletteRam)==33,'palette mismatch')
  emu.log('VTLXX_NES_CHECK_COMPLETE')
 end
end,emu.eventType.endFrame)
