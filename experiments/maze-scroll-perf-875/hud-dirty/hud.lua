-- Host-side observations only. The HUD oracle is based on the last published
-- score, enemy count and phase, not on the dirty mask or CPU work registers.
local hudRows,lastDisplay={},nil
local gateStart,irqAtStart=nil,0
local function hudEntry(name)
 if name=='hudprep' then
  active.calls=(active.calls or 0)+1
 elseif name=='publish' or name=='first' then
  local s=active.state
  local enemies=0
  for j=10,12 do if s[j]>=256 then enemies=enemies+1 end end
  local key=('%d/%d/%d'):format(s[20],enemies,s[23])
  local changed=key~=lastDisplay
  if active.game then
   eq((active.event&52)~=0,changed,'event versus independent displayed tuple')
  end
  local want=(not useGate or not active.game or changed) and 1 or 0
  eq(active.calls or 0,want,'HUD calls '..active.tag)
  eq(active.writes or 0,28*want,'HUD writes '..active.tag)
  eq(active.residentWrites or 0,initial and 28 or 0,'resident separate writes')
  shadow(active.expectedOAM) -- pre-publication, also for ticks with no HUD call
  if visible then stable() end -- the displayed PPU still holds the old image
  hudRows[#hudRows+1]=table.concat({active.tag,key,active.event or -1,
    active.calls or 0,active.writes or 0,active.residentWrites or 0,
    active.gateCost or 0},',')
  lastDisplay=key
 end
end
hook('write',0x234,0x24f,function()
 if not active then return end
 if cat=='hud' then active.writes=(active.writes or 0)+1
 else
  assert(initial and not active.expectedOAM,'HUD slot write outside HUD/resident')
  active.residentWrites=(active.residentWrites or 0)+1
 end
end)
if useGate then
 pc(gatePC,function()
  assert(active.game and not gateStart)
  gateStart=cyc();irqAtStart=spent.nmi or 0
 end)
 pc(gatePC+17,function()
  assert(gateStart)
  active.gateCost=cyc()-gateStart-((spent.nmi or 0)-irqAtStart)
  gateStart=nil
 end)
end
local function logHUD()
 assert(not gateStart)
 for i=1,#hudRows,24 do emu.log('HUD '..table.concat(hudRows,'\nHUD ',i,math.min(i+23,#hudRows))) end
end
