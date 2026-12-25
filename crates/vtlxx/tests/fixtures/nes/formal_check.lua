-- ENTRY and BODY are derived from the vector and the wrapper's JSR operand.
local entry, body, registered = ENTRY_ADDRESS, BODY_ADDRESS, IS_REGISTERED
local reset_seen=false
emu.addMemoryCallback(function() reset_seen=true end,emu.callbackType.exec,RESET_ADDRESS)
local function read(a) return emu.read(a, emu.memType.nesMemory) end
local function time()
 local s=emu.getState()
 return s['ppu.frameCount'],s['ppu.scanline'],s['ppu.cycle']
end
local function safe(f, expected, sl)
 return f==expected and sl>=242 and sl<=260
end
-- Observe the actual controller read, not the nominal reset value of the port.
local shift_phase, port, writes, shift_done = false, nil, 0, false
emu.addMemoryCallback(function(_,v)
 -- RESET clears the result area before the driver sets its first marker.
 if v==0 and not shift_phase and not shift_done then return end
 if v==1 then assert(not shift_phase and not shift_done); shift_phase=true
 else
  assert(v==2 and shift_phase and port~=nil and writes==2,'byte shift access order')
  shift_phase=false; shift_done=true
 end
end,emu.callbackType.write,0x618,0x618,emu.memType.nesMemory)
emu.addMemoryCallback(function(_,v)
 if shift_phase then assert(port==nil and writes==0,'duplicate byte shift read'); port=v end
end,emu.callbackType.read,0x4016,0x4016,emu.memType.nesMemory)
emu.addMemoryCallback(function(_,v)
 if shift_phase then
  assert(port~=nil and v==((port|0x91)>>4),'byte shift MMIO result')
  writes=writes+1
 end
end,emu.callbackType.write,0x2003,0x2003,emu.memType.nesMemory)
local word_phase, word_port = 0, nil
emu.addMemoryCallback(function(_,v)
 if v==0 and word_phase==0 then return end -- RESET
 assert(v==word_phase+1 and v<=2, 'word shift marker order')
 word_phase=v
 if v==2 then
  assert(word_port~=nil, 'missing word shift MMIO read')
  local shifted=(word_port|0x91a7)>>4
  assert(read(0x61c)==(shifted&255) and read(0x61d)==(shifted>>8), 'word shift carry or direction')
 end
end,emu.callbackType.write,0x61b,0x61b,emu.memType.nesMemory)
emu.addMemoryCallback(function(_,v)
 if word_phase==1 then assert(word_port==nil,'duplicate word shift MMIO read'); word_port=v end
end,emu.callbackType.read,0x4016,0x4016,emu.memType.nesMemory)
local entries, bodies, enabled, active = {}, {}, false, nil
local returned, main_writes = {}, {}
local function count(t,f) t[f]=(t[f] or 0)+1 end
emu.addMemoryCallback(function()
 local f= time()
 assert(enabled and active==nil, 'NMI before enable or nested')
 count(entries,f)
 local s=emu.getState()
 local sp=s['cpu.sp']
 if f==100 then local _,sl,d=time(); emu.log(string.format('entry frame=%d scanline=%d dot=%d sp=%02x',f,sl,d,sp)) end
 assert(sp>=0x6a, 'stack bound exceeded at NMI entry')
 active={frame=f, count=0, dma=false, phase=0, sp=sp,
  a=s['cpu.a'], x=s['cpu.x'], y=s['cpu.y'],
  ps=read(0x100+sp+1), pc=read(0x100+sp+2)+256*read(0x100+sp+3)}
end,emu.callbackType.exec,entry)
if registered then
 emu.addMemoryCallback(function()
  assert(active, 'body without entry')
  count(bodies,active.frame)
 end,emu.callbackType.exec,body)
end
emu.addMemoryCallback(function(a)
 if active and a==active.pc then
  local s=emu.getState()
  assert(s['cpu.sp']==active.sp+3 and s['cpu.a']==active.a and s['cpu.x']==active.x and s['cpu.y']==active.y,
   'CPU registers or SP not restored')
  assert((s['cpu.ps'] & 0xcf)==(active.ps & 0xcf), 'CPU flags not restored')
  active.cpu_returned=true
 end
end,emu.callbackType.exec,0x8000,0xffff)
emu.addMemoryCallback(function(a,v)
 local f,sl,d=time()
 if a==0x2000 and (v & 0x80)~=0 then
  assert(not enabled, 'duplicate NMI enable')
  assert(next(entries)==nil and read(0x605)==0,'NMI before enable')
  enabled=true
  emu.log(string.format('enable frame=%d scanline=%d dot=%d',f,sl,d))
 end
 if a==0x604 then
  count(main_writes,f)
  if active then
   assert(active.cpu_returned,'main resumed without CPU return')
   if registered then
    assert(active.dma and active.count==256 and active.phase==7,'missing DMA or PPU transfer')
    for i=0,255 do
     local expected=i
     if i%4==2 then expected=i & 0xe3 end
     assert(emu.read(i,emu.memType.nesSpriteRam)==expected,'OAM mismatch '..i)
    end
    for i=0,2 do assert(emu.read(i,emu.memType.nesNametableRam)==i+1,'VRAM mismatch '..i) end
   end
   count(returned,active.frame)
   active=nil
  end
 end
 if not active then return end
 if a==0x4014 then
  assert(registered and not active.dma and v==2,'DMA page or duplicate')
  assert(f==active.frame and ((sl==241 and d>1) or (sl>=242 and sl<=260)),'DMA start outside VBlank')
  active.dma=true
  if f==100 then emu.log(string.format('DMA start scanline=%d dot=%d',sl,d)) end
 elseif a==0x2004 and active.dma then
  assert(active.count<256 and v==active.count,'DMA content/order')
  active.count=active.count+1
  if active.count==256 then
   assert(safe(f,active.frame,sl),'DMA end outside VBlank')
   if f==100 then emu.log(string.format('DMA final write scanline=%d dot=%d',sl,d)) end
  end
 elseif a==0x2006 and active.dma and active.count==256 then
  active.phase=active.phase+1
  assert((active.phase==1 and v==0x20) or (active.phase==2 and v==0),'PPU address sequence')
 elseif a==0x2007 and active.dma and active.count==256 then
  assert(active.phase>=2 and active.phase<=4 and v==active.phase-1 and safe(f,active.frame,sl),'PPU transfer outside VBlank or wrong value frame '..f)
  active.phase=active.phase+1
 elseif a==0x2005 and active.dma and active.count==256 then
  assert(active.phase>=5 and active.phase<=6 and v==0 and safe(f,active.frame,sl),'scroll restore')
  active.phase=active.phase+1
  if f==100 and active.phase==7 then emu.log(string.format('scroll final write scanline=%d dot=%d',sl,d)) end
 end
end,emu.callbackType.write,0x0604,0x4014,emu.memType.nesMemory)
emu.addEventCallback(function()
 local f=time()
 if f>=100 and f<=107 then
  assert(entries[f]==1 and returned[f]==1 and active==nil,'missing or duplicate NMI/return frame '..f..' enabled='..tostring(enabled)..' entries='..tostring(entries[f])..' returns='..tostring(returned[f]))
  assert((bodies[f] or 0)==(registered and 1 or 0),'wrong body count frame '..f)
  assert((main_writes[f] or 0)>0,'main did not progress frame '..f)
 end
 if f==108 then
  assert(reset_seen and enabled,'RESET or NMI enable missing')
  assert(read(0x600)==21 and read(0x601)==35 and read(0x602)==73 and read(0x603)==89,'workload result')
  assert(read(0x606)==0 and read(0x607)==0x12 and read(0x608)==0x34 and read(0x609)==0x34,'ordinary byte selector result')
  assert(read(0x610)==0x34 and read(0x611)==0x12,'initial storage byte reads')
  assert(read(0x612)==0x56 and read(0x613)==0xAB,'whole storage Cell after byte writes')
  assert(read(0x614)==0x56 and read(0x615)==0xAB,'storage byte reads after writes')
  assert(read(0x616)==89 and read(0x617)==42,'ordinary static byte seeds')
  assert(word_phase==2,'missing word shift')
  assert(shift_done and read(0x61a)==((port|0x91)>>4) and read(0x619)==2*read(0x61a),'byte shift Cell result')
  if registered then assert(read(0x605)>0,'body side effect missing') end
  if not registered then assert(read(0x605)==0,'unregistered body ran') end
  emu.log('formal frames 100-107 verified')
  emu.log('VTLXX_NES_CHECK_COMPLETE')
 end
end,emu.eventType.endFrame)
