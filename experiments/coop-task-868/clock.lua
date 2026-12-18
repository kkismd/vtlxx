-- Each row: injected tick; expected state/rem pairs and last tick.
-- Row 2 changes tick immediately after the read; row 3 does not inject.
local rows={{254,2,2,1,0,254},{1,3,0,2,255,1},{nil,3,0,2,254,2},
 {255,3,0,2,1,255},{0,3,0,3,0,0},{0,2,1,4,43,0},{1,3,0,0,37,1}}
local i=0
local function r(a) return emu.read(a,emu.memType.nesMemory) end
local function w(a,v) emu.write(a,v,emu.memType.nesMemory) end
local function at(a,f) emu.addMemoryCallback(f,emu.callbackType.exec,a) end
at(COOP_DISPATCH,function() error('unexpected dispatch') end)
at(SCHEDULER_UPDATE,function()
  i=i+1
  if not rows[i] then return end
  if i==1 then
    assert(r(LAST_TICK)==254)
    w(SLOT_STATE,2);w(REMAINING,2);w(SLOT_STATE+1,1);w(SELECTED,1)
  elseif i==2 then w(PENDING,255)
  elseif i==6 then w(SLOT_STATE+1,4);w(REMAINING+1,43);w(SELECTED,0);w(PENDING,1)
  elseif i==7 then w(SLOT_STATE+1,0);w(REMAINING+1,37) end
  if rows[i][1] then w(TICK,rows[i][1]) end
end)
at(SAMPLED,function() if i==2 then w(TICK,2) end end)
at(UPDATED,function()
 local row=rows[i]
 if not row then return end
 local vals={r(SLOT_STATE),r(REMAINING),r(SLOT_STATE+1),r(REMAINING+1),r(LAST_TICK)}
 for j,v in ipairs(vals) do assert(v==row[j+1],i..':'..j..'='..v) end
 assert(r(PENDING)==0)
 emu.log('row '..i..': '..table.concat(vals,','))
 if i==#rows then emu.log('VTLXX_COOP_917_COMPLETE') end
end)
