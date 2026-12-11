-- Check the generated ROM's APU writes on an enable-anchored 64-frame window.
local enabled, writes, completed = false, {}, {}
local first_frame, last_frame
local marker = false
local initial = {}

local function frame()
 return emu.getState()['ppu.frameCount']
end

emu.addMemoryCallback(function(a,v)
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
  assert(emu.read(0x2001,emu.memType.nesMemory)==0, 'rendering is enabled; the sample should leave it off')
  enabled=true
  first_frame=frame()+1
  last_frame=first_frame+63
  emu.log(string.format('sound enabled frame=%d expected_updates=%d..%d',frame(),first_frame,last_frame))
 end
end,emu.callbackType.write,0x2000,0x4017,emu.memType.nesMemory)

emu.addEventCallback(function()
 local f=frame()
 if not enabled or f<first_frame or f>last_frame then return end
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
