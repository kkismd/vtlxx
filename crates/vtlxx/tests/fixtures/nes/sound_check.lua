-- Check the generated ROM's APU writes on an enable-anchored 64-frame window.
local enabled, writes, completed = false, {}, {}
local enable_frame, first_frame, last_frame
local enable_frame_checked = false
local marker = false
local initial = {}

local function frame()
 return emu.getState()['ppu.frameCount']
end

emu.addMemoryCallback(function(a,v)
 if a==0x2001 then
  assert((v & 0x18)==0, string.format('PPUMASK enabled rendering: $%02x',v))
  assert(not enabled, 'main changed PPUMASK after NMI enable')
 end
 if a>=0x4000 and a<=0x4017 then
  if enabled then
   local f=frame()
   writes[f]=writes[f] or {}
   table.insert(writes[f], {a=a,v=v})
  else
   table.insert(initial, {a=a,v=v})
  end
 end
 if a==0x2000 and (v & 0x80)~=0 then
  assert(not enabled, 'NMI enable repeated')
  assert(#initial==8, string.format('unexpected setup writes to APU/IRQ/DMC registers: %d',#initial))
  local addresses={0x4010,0x4017,0x4015,0x4000,0x4001,0x4002,0x4015,0x4003}
  local values={0x00,0x40,0x00,0xb0,0x08,0xef,0x01,0x00}
  for i=1,8 do
   assert(initial[i].a==addresses[i] and initial[i].v==values[i],
          string.format('setup write %d: got $%04x=$%02x',i,initial[i].a,initial[i].v))
  end
  local state=emu.getState()
  assert(not state['ppu.statusFlags.verticalBlank'], 'NMI enabled before the VBlank flag was consumed')
  enabled=true
  enable_frame=frame()
  first_frame=enable_frame+1
  last_frame=first_frame+63
  emu.log(string.format('sound enabled frame=%d expected_updates=%d..%d',frame(),first_frame,last_frame))
 end
end,emu.callbackType.write,0x2000,0x4017,emu.memType.nesMemory)

emu.addEventCallback(function()
 local f=frame()
 if not enabled then return end
 if not enable_frame_checked and f>=first_frame then
  local enable_writes=writes[enable_frame] or {}
  assert(#enable_writes==0,
         string.format('APU was written %d time(s) on the NMI-enable frame %d',#enable_writes,enable_frame))
  enable_frame_checked=true
 end
 if f<first_frame or f>last_frame then return end
 local ordinal=f-first_frame
 local t=ordinal & 0xff
 local expected_timer=(t & 0x10) | 0xef
 local expected_volume=((t & 0x08) ~ 0x08) | 0xb0
 local actual=writes[f] or {}
 assert(#actual==2, string.format('frame %d has %d APU writes, expected two',f,#actual))
 assert(actual[1].a==0x4002 and actual[1].v==expected_timer,
        string.format('frame %d timer write got $%04x=$%02x expected $4002=$%02x',f,actual[1].a,actual[1].v,expected_timer))
 assert(actual[2].a==0x4000 and actual[2].v==expected_volume,
        string.format('frame %d volume write got $%04x=$%02x expected $4000=$%02x',f,actual[2].a,actual[2].v,expected_volume))
 completed[f]=true
 if f==last_frame then
  for i=0,63 do
   assert(completed[first_frame+i], string.format('missing APU frame %d',first_frame+i))
  end
  marker=true
  emu.log(string.format('sound verified fixed frame window=%d..%d',first_frame,last_frame))
  emu.log('VTLXX_NES_SOUND_COMPLETE')
 end
end,emu.eventType.endFrame)
