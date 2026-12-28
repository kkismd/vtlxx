-- Sparse operand-specific intervals on all ticks; do not take more full traces.
local live, samples, activeRange, extraNmi, answers = false, {}, nil, nil, {}
local starts, points = {}, {}
for i,v in ipairs(ranges) do
  starts[v[1]]=i
  for j=1,#v do points[v[j]]=true end
end
pc(L.nmi,function() if activeRange then assert(not extraNmi);extraNmi=cyc() end end)
pc(L.rti,function()
  if extraNmi then
    local cost=cyc()-extraNmi+7+6 -- acceptance before first PC, RTI after last PC
    assert(cost==98)
    activeRange.t=activeRange.t+cost;extraNmi=nil
  end
end)
for addr in pairs(points) do
  pc(addr,function()
    if not live then return end
    if activeRange then
      local id=activeRange.id;local v=ranges[id];local s=samples[id]
      assert(addr==v[2] or addr==v[3])
      s[1]=s[1]+1;s[2]=s[2]+cyc()-activeRange.t
      if addr==v[3] then s[3]=s[3]+1 end
      activeRange=nil
    end
    if starts[addr] then activeRange={id=starts[addr],t=cyc()} end
  end)
end
local oldStart,oldFinish=profStart,profFinish
profStart=function(tag,t)
  oldStart(tag,t);live=tag;samples={}
  for i in ipairs(ranges) do samples[i]={0,0,0} end
end
profFinish=function(t)
  oldFinish(t);assert(not activeRange and not extraNmi)
  local cols={}
  for i,s in ipairs(samples) do cols[i]=table.concat(s,',') end
  answers[#answers+1]='SITES '..live..' '..table.concat(cols,';');live=false
end
profLog=function()
  -- The runner keeps 500 log messages; group by type, not by tick/chunk.
  -- These arrays are in the same Lua chunk as the unchanged capture code.
  emu.log(table.concat(chunks,'\n'))
  emu.log(table.concat(events,'\n'))
  emu.log(table.concat(answers,'\n'))
end
