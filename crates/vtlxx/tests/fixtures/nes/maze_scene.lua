-- Shared bus observer; the runner prepends this to each maze test.
-- Do not identify game updates by DMA alone: scene publications have their
-- own full-screen transaction, and a stationary pad sample has neither.
local fixture={scene="boot", scenes=0, play=0, n=0, samples=0, updates=0,
               done=false, pad=0, min_margin=math.huge, peak_cycles=0}
local function ram(i) return emu.read(i, emu.memType.nesInternalRam) end
local function sprite(i) return emu.read(i, emu.memType.nesSpriteRam) end
local function vram(i) return emu.read(i, emu.memType.nesNametableRam) end
local function time() return emu.getState() end
local function vblank(s)
  return (s["ppu.scanline"]==241 and s["ppu.cycle"]>1)
    or (s["ppu.scanline"]>=242 and s["ppu.scanline"]<=260)
end
local function safe()
  local s=time()
  assert(vblank(s), string.format("PPU transaction outside VBlank: %d/%d",
         s["ppu.scanline"],s["ppu.cycle"]))
  return s["ppu.frameCount"]
end
local function score() return ram(0x314)+256*ram(0x414) end
local function phase() return ram(0x317) end
local tiles={[" "]=0,S=26,[":"]=27,E=28,R=29,U=30,N=31,W=32,I=33,D=34,A=35,
             M=36,Z=37,P=38,T=39,G=40,O=41,V=42,C=43,L=44}
local function tile(c) return tiles[c] or (16+assert(tonumber(c),"unknown glyph "..c)) end
local function hud(points,enemies,status)
  local line=string.format("S:%05d E:%d %s",points,enemies,status)
  for i=1,64 do
    local expected=i>#line and 0 or tile(line:sub(i,i))
    assert(vram(895+i)==expected,
           string.format("HUD column %d at play %d update %d (%s)",i,fixture.play,fixture.n,line))
  end
end
local rows = {
  "0000000000000000", "0111111111111110", "0100010001000010",
  "0111111101111010", "0100010001000010", "0101111111111110",
  "0101000100010010", "0111111111111010", "0100010000010010",
  "0111011111111110", "0100010001000010", "0111111111111110",
  "0100000000000010", "0000000000000000"
}
local function play_initial(startpad)
  for y=0,27 do
    for x=0,31 do
      local row,col=y//2+1,x//2+1
      assert(vram(y*32+x)==tonumber(rows[row]:sub(col,col))+1,
             string.format("initial maze tile (%d,%d)",x,y))
    end
  end
  hud(0,3,"RUN")
  for i=960,1023 do assert(vram(i)==0,"initial attributes "..i) end
  for i,a in ipairs({{20,196,1,4},{228,196,1,8},{52,84,3,14},{116,84,3,14},{180,84,0,11}}) do
    assert(ram(0x300+i)==a[1] and ram(0x400+i)==a[2]
      and ram(0x307+i)==a[3] and ram(0x407+i)==1
      and ram(0x30e+i)==0 and ram(0x40e+i)==0,"initial actor "..i)
    local j=4*(i-1)
    assert(sprite(j)==a[2]-1 and sprite(j+1)==a[4]
      and sprite(j+2)==0 and sprite(j+3)==a[1],"initial actor OAM "..i)
  end
  for i=20,252,4 do assert(sprite(i)==255,"initial unused sprite "..i) end
  for i=0,7 do
    assert(ram(0x320+i)==0 and ram(0x420+i)==0 and ram(0x328+i)==0
      and ram(0x428+i)==0,"initial shot "..i)
  end
  assert(score()==0 and phase()==0 and ram(0x318)==0,"initial score/phase/event")
  assert(ram(0x319)==4 and ram(0x419)==0 and ram(0x31a)==4,"initial turn state")
  assert(startpad & 8 ~= 0,"play opened without a Start sample")
end
local function static_screen(name)
  local letters={}
  local function line(row,str)
    local start=row*32+(32-#str)//2
    for i=1,#str do letters[start+i-1]=tile(str:sub(i,i)) end
  end
  line(10,name=="title" and "MAZE WARS" or name=="dead" and "GAME OVER" or "GAME CLEAR")
  if name~="title" then line(14,string.format("SCORE %05d",score())) end
  line(18,"PRESS START")
  for i=0,1023 do
    assert(vram(i)==(letters[i] or 0),string.format("stale/missing %s NT byte %03x",name,i))
  end
  for i=0,255,4 do assert(sprite(i)==255,"static sprite visible "..i) end
end
local function check_oam()
  for i=0,255 do
    local shadow=ram(0x200+i)
    if i%4==2 then shadow=shadow&0xe3 end
    assert((i%4==2 and sprite(i)&0xe3 or sprite(i))==shadow,"OAM shadow/bus mismatch "..i)
  end
end
local expected_scene="title"
local mask, enabled, enable_frame, apu=0,false,nil,0
local blank_start, blank_nt={}, {}
local clear_cycle,last_build_write=nil,nil
local notified, clear_at, consumed, notify_frame=0,nil,0,nil
local last_sample_frame,last_update_frame=nil,nil
local pending, dma, oamaddr, writes, addr_high, address=nil,nil,nil,{},nil,nil
local nmi_count={}
local release_seen,startpad=false,0
local freeze, last_pad_cycle=nil,nil
local hwmin,depth_peak=255,0
local terminal_trigger, trigger_count, timer_low=nil,0,nil
local tick, tick_phase, reloads=0,0,0
local function snapshot()
  local t={}
  for _,region in ipairs({{1,5},{8,12},{15,20},{23,26},{32,47}}) do
    for i=region[1],region[2] do t[i]=ram(0x300+i)+256*ram(0x400+i) end
  end
  return t
end
local function check_frozen()
  if freeze then
    for i,value in pairs(freeze) do
      assert(ram(0x300+i)+256*ram(0x400+i)==value,"terminal state not frozen: cell "..i)
    end
  end
end
emu.addMemoryCallback(function(a,v)
  if not enabled or fixture.done then return end
  if a==0 then
    assert(v<=16,"value stack exceeded")
    depth_peak=math.max(depth_peak,v)
  else hwmin=math.min(hwmin,a-0x100) end
end,emu.callbackType.write,0,0)
emu.addMemoryCallback(function(a)
  if enabled and not fixture.done then hwmin=math.min(hwmin,a-0x100) end
end,emu.callbackType.write,0x100,0x1ff)
emu.addMemoryCallback(function(_,v)
  if not enabled or fixture.done then return end
  if v==0 then clear_at=notified; clear_cycle=time()["cpu.cycleCount"]
  else
    assert(v==1 and vblank(time()) and tick_phase==3,"NMI notification outside VBlank or missing diagnostic tick")
    tick_phase=0
    local f=time()["ppu.frameCount"]
    assert(not nmi_count[f],"duplicate NMI notification")
    nmi_count[f]=true; notified=notified+1; notify_frame=f
  end
end,emu.callbackType.write,0x610)
local function fresh()
  local f=safe()
  assert(clear_at and notify_frame==f and notified>consumed and notified>clear_at,
         "expected clear then fresh NMI")
  consumed=notified; clear_at=nil
  return f
end
emu.addEventCallback(function()
  if enabled and not fixture.done then
    local f=time()["ppu.frameCount"]
    -- endFrame reports the NMI before the next frame (depending on reset phase).
    if f>enable_frame+2 then
      assert(nmi_count[f-1] or nmi_count[f],"NMI continuity lost")
      assert(nmi_count[f-1],"NMI stopped during scene transition")
    end
  end
end,emu.eventType.endFrame)
emu.addMemoryCallback(function(_,v)
  if enabled and not fixture.done then assert(mask==0 and expected_scene,"APU changed during active scene") end
  apu=v
end,emu.callbackType.write,0x4015)
emu.addMemoryCallback(function(_,v)
  if enabled and not fixture.done then
    assert(tick_phase==0 and v==(tick&0x10|0xef) and vblank(time()),"NMI diagnostic timer")
    tick_phase=1
  end
end,emu.callbackType.write,0x4002)
emu.addMemoryCallback(function(_,v)
  if enabled and not fixture.done then
    assert(tick_phase==1 and v==((tick&8)~8|0xb0) and vblank(time()),"NMI diagnostic volume")
    tick_phase=2
  end
end,emu.callbackType.write,0x4000)
emu.addMemoryCallback(function(_,v)
  if enabled and not fixture.done then
    assert(tick_phase==2 and v==(tick+1)&255,"NMI diagnostic tick")
    tick=v; tick_phase=3
  end
end,emu.callbackType.write,0x640)
emu.addMemoryCallback(function(_,v)
  if enabled and not fixture.done then
    assert(expected_scene=="play" and mask==0 and apu==3 and v==0,"Pulse1 length reload outside play setup")
    reloads=reloads+1
  end
end,emu.callbackType.write,0x4003)
emu.addMemoryCallback(function(_,v)
  if enabled and not fixture.done then
    assert(fixture.scene=="play" and pending and not expected_scene and trigger_count==0 and timer_low==nil,"unexpected Pulse2 timer")
    timer_low=v
  end
end,emu.callbackType.write,0x4006)
emu.addMemoryCallback(function(_,v)
  if not enabled or fixture.done then return end
  assert(fixture.scene=="play" and pending and not expected_scene,"Pulse2 retrigger outside game update")
  trigger_count=trigger_count+1
  assert(trigger_count<=1,"multiple Pulse2 triggers per update")
  terminal_trigger=v
end,emu.callbackType.write,0x4007)
emu.addMemoryCallback(function(_,v)
  if fixture.done then return end
  if not enabled then
    if v&0x80~=0 then
      assert(v==0x80 and mask==0,"NMI must enable once with rendering off")
      assert(not time()["ppu.statusFlags.verticalBlank"],"old PPUSTATUS edge")
      enabled,enable_frame=true,time()["ppu.frameCount"]
      blank_start={frame=enable_frame,cycle=time()["cpu.cycleCount"]}
    end
  else
    assert(v==0x80,"NMI disabled or PPUCTRL changed after startup")
    if dma then dma.ctrl=true end
  end
end,emu.callbackType.write,0x2000)
emu.addMemoryCallback(function()
  addr_high=nil
end,emu.callbackType.read,0x2002)
emu.addMemoryCallback(function(_,v)
  if addr_high==nil then addr_high=v&0x3f
  else address=addr_high*256+v; addr_high=nil end
end,emu.callbackType.write,0x2006)
emu.addMemoryCallback(function(_,v)
  if fixture.done then return end
  assert(enabled and address,"PPUDATA before NMI or without PPUADDR")
  if dma then
    assert(dma.count==256 and safe()==dma.frame,"HUD transfer outside same DMA VBlank")
    assert(address==0x2380+#writes and #writes<16,"wrong HUD transfer address/order")
    writes[#writes+1]=v
  else
    assert(mask==0 and expected_scene,"full-screen transfer with rendering enabled")
    last_build_write=time()["cpu.cycleCount"]
    if address>=0x2000 and address<=0x23ff then blank_nt[address-0x2000]=true end
  end
  address=(address+1)&0x3fff
end,emu.callbackType.write,0x2007)
local function stage()
  if enabled and mask==0 and not fixture.done then last_build_write=time()["cpu.cycleCount"] end
end
emu.addMemoryCallback(stage,emu.callbackType.write,0x200,0x2ff)
emu.addMemoryCallback(stage,emu.callbackType.write,0x620,0x62f)
emu.addMemoryCallback(function(_,v)
  if not enabled or fixture.done then return end
  assert(v==0,"OAMADDR must reset to zero")
  oamaddr=safe()
end,emu.callbackType.write,0x2003)
emu.addMemoryCallback(function(_,v)
  if fixture.done then return end
  local f=fresh()
  assert(v==2 and oamaddr==f and not dma,"OAM DMA page/order")
  oamaddr=nil
  if expected_scene then
    assert(mask==0 and not pending,"scene DMA mistaken for update")
    assert(last_build_write and clear_cycle>last_build_write,"scene used pre-completion notification")
    for i=0,1023 do assert(blank_nt[i],"scene transfer omitted NT byte "..i) end
  else
    assert(mask==0x1e and fixture.scene=="play" and pending and pending.reads==8,
           "game DMA without one complete pad sample")
  end
  assert(not last_update_frame or f>last_update_frame,"duplicate DMA frame")
  dma={frame=f,count=0,scroll=0,ctrl=false}
  writes={}
end,emu.callbackType.write,0x4014)
emu.addMemoryCallback(function(_,v)
  if fixture.done or not enabled then return end
  assert(dma and dma.count<256,"unexpected OAM DATA write")
  assert(v==ram(0x200+dma.count),"DMA write content/order")
  dma.count=dma.count+1
  if dma.count==256 then assert(safe()==dma.frame,"DMA end outside VBlank") end
end,emu.callbackType.write,0x2004)
local function margin(s) return (261*341-s["ppu.scanline"]*341-s["ppu.cycle"])//3 end
emu.addMemoryCallback(function(_,v)
  if fixture.done or not enabled then return end
  assert(dma and dma.count==256 and safe()==dma.frame and v==0 and dma.ctrl,
         "scroll before DMA/CTRL or outside same VBlank")
  dma.scroll=dma.scroll+1; assert(dma.scroll<=2,"duplicate scroll")
  if dma.scroll~=2 or expected_scene then return end
  assert(#writes==16,"incomplete HUD transfer")
  local s=time()
  fixture.min_margin=math.min(fixture.min_margin,margin(s))
  fixture.peak_cycles=math.max(fixture.peak_cycles,pending.work_cycles)
  assert(dma.frame==last_update_frame+1,"representative game missed publication frame")
  last_update_frame=dma.frame
  check_oam()
  fixture.updates=fixture.updates+1
  dma=nil; pending=nil; writes={}
  local event=ram(0x318)
  local expected_tone=nil
  for _,e in ipairs({{16,0xc0,0x48},{32,0x50,0x48},{8,0xa0,0x38},
                     {4,0x80,0x38},{1,0x40,0x28},{2,0x60,0x28}}) do
    if event&e[1]~=0 then expected_tone=e; break end
  end
  if expected_tone then
    assert(trigger_count==1 and timer_low==expected_tone[2] and terminal_trigger==expected_tone[3],
           "Pulse2 event priority")
  else assert(trigger_count==0 and timer_low==nil,"Pulse2 retrigger without event") end
  if phase()~=0 then
    local value=phase()
    assert(value==1 or value==2,"invalid game phase")
    assert(trigger_count==1 and terminal_trigger==0x48 and timer_low==(value==2 and 0xc0 or 0x50),
           "terminal Pulse2 was not triggered once with the correct priority")
    freeze=snapshot()
    expected_scene=value==2 and "dead" or "win"
  end
  if fixture.on_update then fixture.on_update() end
end,emu.callbackType.write,0x2005)
emu.addMemoryCallback(function(_,v)
  if fixture.done then return end
  if not enabled then mask=v; return end
  local f=safe()
  if v==0 then
    assert((mask~=0 or fixture.scene=="boot") and expected_scene and not dma and not pending,
           "unexpected blanking")
    -- This consumes the transition-start notification, not the later scene
    -- publication notification. They must be distinct.
    fresh()
    check_frozen()
    blank_start={frame=f,cycle=time()["cpu.cycleCount"]}; blank_nt={}; last_build_write=nil
    mask=0
    return
  end
  assert(expected_scene and mask==0 and dma and dma.frame==f and dma.scroll==2 and dma.ctrl
         and dma.count==256,"scene displayed without complete same-VBlank DMA/scroll")
  local name=expected_scene
  assert(v==(name=="play" and 0x1e or 0x0a),"wrong scene rendering mask")
  assert(#writes==(name=="play" and 16 or 0),"wrong scene HUD transfer")
  check_oam()
  local palette={0x0f,0x01,0x21,0x30}
  for i=0,31 do
    assert(emu.read(i,emu.memType.nesPaletteRam)==palette[i%4+1],"scene palette mismatch "..i)
  end
  fixture.scenes=fixture.scenes+1
  fixture.scene=name; fixture.samples=0; fixture.n=0; release_seen=false
  fixture.blank_frames=f-blank_start.frame
  emu.log(string.format("scene %d %s frame=%d blank=%d frames/%d cycles margin=%d",
      fixture.scenes,name,f,fixture.blank_frames,time()["cpu.cycleCount"]-blank_start.cycle,margin(time())))
  if name=="play" then
    fixture.play=fixture.play+1
    play_initial(startpad)
    freeze=nil
    assert(apu==3 and reloads==fixture.play,"both pulses must be enabled/reloaded for play")
  else
    static_screen(name)
    check_frozen()
    assert(apu==(name=="title" and 0 or 2),"scene APU enable mask")
  end
  last_update_frame=f; last_sample_frame=f
  expected_scene=nil; dma=nil; mask=v; writes={}
  if fixture.on_scene then fixture.on_scene() end
end,emu.callbackType.write,0x2001)
emu.addEventCallback(function()
  if fixture.done then emu.setInput({},0); return end
  emu.setInput(fixture.choose_input and fixture.choose_input() or {},0)
end,emu.eventType.inputPolled)
emu.addMemoryCallback(function(_,v)
  if fixture.done then return end
  assert(enabled and mask~=0 and not expected_scene and not dma,"pad sample during screen transition")
  if v==1 then
    local f=time()["ppu.frameCount"]
    assert(not pending,"sample before previous transaction completed")
    if fixture.scene=="play" then
      if fixture.n==0 then
        assert(ram(0x315)==startpad and ram(0x316)==startpad,"starter pad not synchronized")
      end
      fixture.n=fixture.n+1
      trigger_count=0; terminal_trigger=nil; timer_low=nil
    else
      fresh()
      assert(f==last_sample_frame+1,"static screen must sample once each fresh NMI")
      last_sample_frame=f
    end
    fixture.samples=fixture.samples+1
    pending={reads=0,strobe=true,pad=0,cycle=time()["cpu.cycleCount"]}
    if fixture.on_sample then fixture.on_sample() end
  else
    assert(v==0 and pending and pending.strobe,"pad strobe order")
    pending.strobe=false
  end
end,emu.callbackType.write,0x4016)
emu.addMemoryCallback(function(_,v)
  if fixture.done then return end
  assert(pending and not pending.strobe and pending.reads<8,"extra pad read")
  pending.pad=pending.pad | ((v&1)<<pending.reads)
  pending.reads=pending.reads+1
  if pending.reads~=8 then return end
  fixture.pad=pending.pad
  if fixture.scene~="play" then
    check_frozen()
    local pressed=(pending.pad&8)~=0
    if pressed and release_seen then
      expected_scene=fixture.scene=="title" and "play" or "title"
      if expected_scene=="play" then startpad=pending.pad end
    elseif not pressed then release_seen=true end
    if fixture.on_static_pad then fixture.on_static_pad(pending.pad) end
    pending=nil
  end
end,emu.callbackType.read,0x4016)
-- Measure actual game work from strobe to request for fresh publication NMI.
emu.addMemoryCallback(function(_,v)
  if enabled and not fixture.done and v==0 and pending and fixture.scene=="play" then
    pending.work_cycles=time()["cpu.cycleCount"]-pending.cycle
  end
end,emu.callbackType.write,0x610)
function fixture.finish(marker)
  assert(fixture.updates>0 and depth_peak<=16,"no verified updates")
  emu.log(string.format("maze verified scenes=%d updates=%d peak pad-to-clear=%d cycles min VBlank=%d cycles deepest stack write=$01%02x value stack=%d",
                        fixture.scenes,fixture.updates,fixture.peak_cycles,fixture.min_margin,hwmin,depth_peak))
  fixture.done=true
  emu.log(marker)
end
