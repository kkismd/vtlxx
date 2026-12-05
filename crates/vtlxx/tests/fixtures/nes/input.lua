local frames=0
emu.addEventCallback(function()
 frames=frames+1
 if frames==3 then
  assert(emu.read(0x10,emu.memType.nesInternalRam)==1 and emu.read(0x12,emu.memType.nesInternalRam)==1,'input press missing')
 elseif frames==8 then
  assert(emu.read(0x10,emu.memType.nesInternalRam)==1 and emu.read(0x12,emu.memType.nesInternalRam)==0,'input release missing')
  emu.log('VTLXX_NES_CHECK_COMPLETE')
 end
end,emu.eventType.endFrame)
