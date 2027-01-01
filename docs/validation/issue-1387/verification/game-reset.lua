local mask=0;local cycle=0;local title=0;local play=0;local prior=nil;local onscreen=false;local done=false
local M=emu.memType;local T=emu.callbackType
emu.addMemoryCallback(function(a,v) mask=v end,T.write,0x2001,0x2001,emu.cpuType.nes,M.nesMemory)
emu.addEventCallback(function()
 local f=emu.getState()['ppu.frameCount']
 emu.setInput({start=(mask==0x0a and f%14>=7),right=(mask==0x1e)},0)
end,emu.eventType.inputPolled)
local function frame()
 local s=emu.getScreenBuffer();local row={}
 for j=1,61440 do row[j]=string.pack('I4',s[j]) end
 return table.concat(row)
end
emu.addEventCallback(function()
 if done then return end
 if mask==0x0a then
  title=title+1
  if title>=2 then
   if not prior then prior=frame()
   elseif cycle==1 then assert(frame()==prior,'reset title pixels');onscreen=true end
  end
 elseif mask==0x1e then
  play=play+1
  if play==10 then
   if cycle==0 then assert(prior~=nil);cycle=1;mask=0;title=0;play=0;emu.reset()
   else
    assert(onscreen and emu.read(0, M.nesSpriteRam)==14 and emu.read(3,M.nesSpriteRam)==64)
    emu.log('PASS active game -> emulator RESET -> original title all 61440 pixels -> new play with active marker')
    done=true
   end
  end
 end
end,emu.eventType.endFrame)
