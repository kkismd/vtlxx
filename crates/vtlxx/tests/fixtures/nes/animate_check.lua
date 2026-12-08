-- Verify the actual registered NMI PPU update stream, independent of screenshots.
local enabled, phase, transaction_frame = false, 0, nil
local completed, frames, values = {}, {}, {}
local first_frame, last_frame = nil, nil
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
  emu.log(string.format('animate enabled frame=%d scanline=%d dot=%d palette=%02x,%02x,%02x,%02x',
                       f,sl,d,emu.read(0,emu.memType.nesPaletteRam),emu.read(1,emu.memType.nesPaletteRam),
                       emu.read(2,emu.memType.nesPaletteRam),emu.read(3,emu.memType.nesPaletteRam)))
  return
 end
 if not enabled then return end
 if a==0x2000 or a==0x2001 then error('main changed PPU control or rendering after NMI enable') end

 if a==0x2006 then
  local f=safe_vblank()
  if phase==0 then
   assert(v==0x3f, 'NMI did not select palette address $3F01')
   transaction_frame=f
   phase=1
   first_frame=first_frame or f
  elseif phase==1 then
   assert(v==0x01, 'NMI palette low address is not $01')
   phase=2
  elseif phase==3 then
   assert(v==0x20, 'NMI did not leave palette address space via $2000')
   phase=4
  elseif phase==4 then
   assert(v==0x00, 'NMI did not restore nametable address $2000')
   phase=5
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
  if phase==5 then
   phase=6
  elseif phase==6 then
   phase=0
   local ordinal=#values
   assert(ordinal==#completed+1, 'more than one palette write in an NMI frame')
   assert(frames[ordinal-1]==nil or f==frames[ordinal-1]+1,
          'NMI palette update missing or duplicated a frame')
   completed[ordinal]=true
   frames[ordinal]=f
   last_frame=f
   transaction_frame=nil
  else
   error('scroll write before palette/address restoration completed')
  end
 end
end,emu.callbackType.write,0x2000,0x2007,emu.memType.nesMemory)

emu.addEventCallback(function()
 local f=time()
 if #completed>=required_updates and not marker then
  assert(#completed==required_updates, 'unexpected extra NMI before phase observation')
  if required_updates>=32 then assert(completed[32] and values[32]==0x21, '32nd NMI did not switch to $21') end
  if required_updates>=64 then assert(completed[64] and values[64]==0x01, '64th NMI did not return to $01') end
  for i=2,required_updates do assert(frames[i]==frames[i-1]+1, 'NMI frame sequence has a gap or duplicate') end
  if required_updates>=64 then assert(last_frame-first_frame==63, '64 NMI updates did not span 64 consecutive frames') end
  for i=0,31 do
   local expected=(i==1) and values[required_updates] or ((i==2) and 0x30 or ((i==3) and 0x16 or 0x0f))
   assert(emu.read(i,emu.memType.nesPaletteRam)==expected,
          string.format('palette entry %02x changed: got $%02x expected $%02x',i,emu.read(i,emu.memType.nesPaletteRam),expected))
  end
  marker=true
  emu.log(string.format('animate verified count=%d first=%d last=%d',#completed,first_frame,last_frame))
  emu.log('VTLXX_NES_ANIMATE_COMPLETE')
 end
end,emu.eventType.endFrame)
