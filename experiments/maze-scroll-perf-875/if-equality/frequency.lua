-- Count all visits, not only the seven ticks expanded into full PC traces.
local sums, points, eqActive, eqNmiAt = {}, {}, nil, nil
for id,t in ipairs(eqsites) do
  sums[id]={0,0,0,0,0,0} -- calls, low different, high different, equal, cycles, NMI
  for _,a in ipairs({t.start,t.body,t.miss}) do points[a]=true end
end
pc(eqNmi,function() if eqActive then assert(not eqNmiAt);eqNmiAt=cyc() end end)
pc(eqRti,function()
  if eqNmiAt then
    eqActive.start=eqActive.start+cyc()-eqNmiAt+7+6 -- interrupt acceptance and RTI
    sums[eqActive.id][6]=sums[eqActive.id][6]+1;eqNmiAt=nil
  end
end)
for addr in pairs(points) do
  pc(addr,function()
    local now=cyc()
    if eqActive then
      local id=eqActive.id; local t=eqsites[id]
      assert(addr==t.body or addr==t.miss)
      assert((addr==t.body)==eqActive.yes and not eqNmiAt)
      sums[id][5]=sums[id][5]+now-eqActive.start
      eqActive=nil
    end
    for id,t in ipairs(eqsites) do
      if addr==t.start then
        assert(not eqActive)
        local a=reg(t.left)
        local b=tonumber(t.right) or reg(t.right)
        local path=(a%256~=b%256) and 2 or (a~=b and 3 or 4)
        sums[id][1]=sums[id][1]+1;sums[id][path]=sums[id][path]+1
        eqActive={start=now,id=id,yes=((a==b)==t.equal)}
      end
    end
  end)
end
local function frequencyLog()
  assert(not eqActive and not eqNmiAt)
  for id,s in ipairs(sums) do emu.log('FREQUENCY '..id..' '..table.concat(s,' ')) end
end
