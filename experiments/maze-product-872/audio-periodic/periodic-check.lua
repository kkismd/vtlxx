-- Appended to the unchanged game's observer and the MMIO-adapted #1113 oracle.
-- The expected pitch/volume is a table indexed by PPU frame, never by RAM.
local startup={{0x4010,0},{0x4017,64},{0x4015,0}}
local setup={{0x4000,176},{0x4001,8},{0x4002,239},{0x640,0},{0x4015,1},{0x4003,0}}
local timers={239,239,255,255}
local volumes={184,176,184,176}
local nr,ns,initActive,initDone=0,0,false,false
local ordinal,phase,begin,elapsed,returnTo=0,0,nil,nil,nil
local restored,tracking,cpus,lowSP=0,{}, {},255
local completedAudio=false
at(entry.apuinit,function()
 assert(main and not enabled and initEnd and not initActive and not initDone and nr==#startup)
 assert(opening==0 and rd(depth)==0)
 initActive=true
end)
at(stop.apuinit-1,function()
 assert(initActive and ns==#setup and rd(depth)==0)
 initActive=false;initDone=true
end)
local function observe(a,v)
 if a==0x4014 or a==0x4016 then assert(not begin and not initActive);return end
 if not main then
  if a==0x640 then assert(v==0 and nr==#startup);return end -- RESET clears all RAM
  nr=nr+1;assert(startup[nr] and a==startup[nr][1] and v==startup[nr][2],'RESET APU sequence')
 elseif initActive then
  ns=ns+1;assert(setup[ns] and a==setup[ns][1] and v==setup[ns][2],'APU initialization order/value')
 else
  assert(enabled and initDone and begin and frame()==enableFrame+ordinal,'steady APU owner')
  local group=((ordinal-1)//8)%4+1
  local reg={0x4002,0x4000,0x640}
  local val={timers[group],volumes[group],ordinal%256}
  phase=phase+1
  assert(reg[phase]==a and val[phase]==v,('periodic sequence/value n=%d step=%d reg=%04x got=%d expected=%s'):format(ordinal,phase,a,v,tostring(val[phase])))
 end
end
onwrite(0x4000,0x401f,observe);onwrite(0x640,0x640,observe)
onwrite(0x610,0x610,function(_,v)
 if v~=1 then assert(not begin);return end
 assert(begin and phase==3 and rd(0x640)==ordinal%256,'notification before periodic update')
 phase=4
end)
at(NMI,function()
 assert(initDone and not begin and not returnTo and restored==ordinal)
 assert(frame()-enableFrame==ordinal+1,'missing or extra periodic NMI')
 ordinal=frame()-enableFrame
 phase=0;begin=cyc()-7
 local s=st();local top=s['cpu.sp'];local pc=rd(0x102+top)+256*rd(0x103+top)
 returnTo=pc
 cpus={sp=top+3,a=s['cpu.a'],x=s['cpu.x'],y=s['cpu.y'],p=rd(0x101+top)}
 if not tracking[pc] then
  tracking[pc]=true
  at(pc,function()
   if begin or returnTo~=pc then return end
   local r=st();assert(phase==4 and r['cpu.sp']==cpus.sp and r['cpu.a']==cpus.a and r['cpu.x']==cpus.x and r['cpu.y']==cpus.y and (r['cpu.ps']&0xcf)==(cpus.p&0xcf),'RTI register restore')
   restored=restored+1;returnTo=nil
  end)
 end
end)
onwrite(0x100,0x1ff,function(a) if begin then lowSP=math.min(lowSP,a-0x101) end end)
at(RTI,function()
 assert(begin and phase==4,'RTI without four ordered stores')
 local dt=cyc()+6-begin
 assert(not elapsed or elapsed==dt,'inconsistent NMI cost')
 elapsed=dt;begin=nil
 if ordinal==1 or (longRun and ordinal>=255 and ordinal<=257) then
  emu.log(('APU n=%d frame=%d tick=%d cycles=%d'):format(ordinal,frame(),rd(0x640),elapsed))
 end
end)
emu.addEventCallback(function()
 if completed and not completedAudio and (not longRun or restored>=257) then
  assert(initDone and not begin and not returnTo and restored==ordinal)
  if longRun then
   assert(idled and published==#want);image();ppuOAM(previousPPU);shadow(previousPPU);ramHUD(publishedHUD)
  end
  emu.log(('APUCHECK enable=%d restored=%d cycles=%d nmiMinSP=%d'):format(enableFrame,restored,elapsed,lowSP))
  emu.log('VTLXX_PERIODIC_COMPLETE');completedAudio=true
 end
end,emu.eventType.endFrame)
