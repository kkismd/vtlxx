-- Verify the actual registered NMI PPU update stream, independent of screenshots.
local enabled, phase, transaction_frame = false, 0, nil
local completed, update_count, value_by_frame, values = {}, {}, {}, {}
local enable_frame, first_expected_frame, last_expected_frame
local marker = false
local required_updates = 64 -- replaced by the private test driver for phase captures

local function time()
 local s=emu.getState()
 return s['ppu.frameCount'],s['ppu.scanline'],s['ppu.cycle']
end

local function safe_vblank()
 local f,sl,d=time()
 assert(((sl==241 and d>1) or (sl>=242 and sl<=260)),
        string.format('PPU update outside safe VBlank: frame=%d scanline=%d dot=%d',f,sl,d))
 return f
end

emu.addMemoryCallback(function(a,v)
 if a==0x2000 and (v & 0x80)~=0 then
  assert(not enabled, 'NMI/rendering enable repeated')
  enabled=true
  local f,sl,d=time()
  local s=emu.getState()
  assert(not s['ppu.statusFlags.verticalBlank'], 'NMI enabled before the VBlank flag was consumed')
  assert(emu.read(0,emu.memType.nesPaletteRam)==0x0f and emu.read(1,emu.memType.nesPaletteRam)==0x01,
         'initial palette phase is not independently initialized to $01')
  assert(emu.read(2,emu.memType.nesPaletteRam)==0x30 and emu.read(3,emu.memType.nesPaletteRam)==0x16,
         'checker palette was not initialized before NMI enable')
  enable_frame=f
  first_expected_frame=f+1
  last_expected_frame=first_expected_frame+required_updates-1
  emu.log(string.format('animate enabled frame=%d scanline=%d dot=%d expected_updates=%d..%d',
                        f,sl,d,first_expected_frame,last_expected_frame))
  return
 end
 if not enabled then return end
 if a==0x2000 or a==0x2001 then error('main changed PPU control or rendering after NMI enable') end

 if a==0x2006 then
  local f=safe_vblank()
  if phase==0 then
   assert(v==0x3f, 'NMI did not select palette address $3F01')
   transaction_frame=f
   local ordinal=#completed+1
   local expected_frame=first_expected_frame+ordinal-1
   assert(f==expected_frame,
          string.format('NMI update %d occurred on frame %d; enable frame %d requires %d',
                        ordinal,f,enable_frame,expected_frame))
   phase=1
  elseif phase==1 then
   assert(v==0x01, 'NMI palette low address is not $01')
   phase=2
  elseif phase==3 then
   assert(v==0x3f, 'NMI did not return to palette address $3F00 before leaving palette space')
   phase=4
  elseif phase==4 then
   assert(v==0x00, 'NMI did not select palette exit address $3F00')
   phase=5
  elseif phase==5 then
   assert(v==0x20, 'NMI did not leave palette address space via $2000')
   phase=6
  elseif phase==6 then
   assert(v==0x00, 'NMI did not restore nametable address $2000')
   phase=7
  else
   error('unexpected PPUADDR write in animation handler')
  end
  assert(transaction_frame==f, string.format('PPU address sequence crossed a frame: start=%d now=%d',transaction_frame,f))
 elseif a==0x2007 then
  local f=safe_vblank()
  assert(phase==2, 'unexpected PPUDATA write or missing palette address')
  assert(f==transaction_frame, 'palette transfer crossed a frame')
  local ordinal=#values+1
  local expected=1 | (ordinal & 0x20)
  assert(v==expected, string.format('palette value at NMI %d: got $%02x expected $%02x',ordinal,v,expected))
  values[ordinal]=v
  phase=3
 elseif a==0x2005 then
  local f=safe_vblank()
  assert(f==transaction_frame, 'scroll restore crossed a frame')
  assert(v==0, 'scroll value is not zero')
  if phase==7 then
   phase=8
  elseif phase==8 then
   phase=0
   local ordinal=#values
   assert(ordinal==#completed+1, 'more than one palette write in an NMI frame')
   completed[ordinal]=true
   update_count[f]=(update_count[f] or 0)+1
   assert(update_count[f]==1, 'duplicate NMI palette update in one frame')
   value_by_frame[f]=values[ordinal]
   transaction_frame=nil
  else
   error('scroll write before palette/address restoration completed')
  end
 end
end,emu.callbackType.write,0x2000,0x2007,emu.memType.nesMemory)

emu.addEventCallback(function()
 local f=time()
 local observed_nmi_frame=f -- Mesen's endFrame callback reports the frame containing the VBlank update
 if enabled and observed_nmi_frame>=first_expected_frame and observed_nmi_frame<=last_expected_frame then
  local ordinal=observed_nmi_frame-first_expected_frame+1
  assert(update_count[observed_nmi_frame]==1,
         string.format('expected exactly one NMI completion on frame %d (ordinal %d)',observed_nmi_frame,ordinal))
  local expected_value=1 | (ordinal & 0x20)
  assert(value_by_frame[observed_nmi_frame]==expected_value,
         string.format('palette value on expected frame %d: got $%02x expected $%02x',
                       observed_nmi_frame,value_by_frame[observed_nmi_frame],expected_value))
  if required_updates>=32 and ordinal==32 then
   assert(expected_value==0x21, '32nd expected frame is not the $21 phase')
  end
  if required_updates>=64 and ordinal==64 then
   assert(expected_value==0x01, '64th expected frame is not the $01 phase')
  end
  if observed_nmi_frame==last_expected_frame then
  for i=0,31 do
   local final_value=1 | (required_updates & 0x20)
   local expected=(i==1) and final_value or ((i==2) and 0x30 or ((i==3) and 0x16 or 0x0f))
   assert(emu.read(i,emu.memType.nesPaletteRam)==expected,
          string.format('palette entry %02x changed: got $%02x expected $%02x',i,emu.read(i,emu.memType.nesPaletteRam),expected))
  end
   marker=true
   emu.log(string.format('animate verified fixed window=%d..%d endFrame_callback=%d',
                         first_expected_frame,last_expected_frame,f))
   emu.log('VTLXX_NES_ANIMATE_COMPLETE')
  end
 end
end,emu.eventType.endFrame)
