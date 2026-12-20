-- Direct conditions have neither rt_pop_condition nor a result Cell. Use their own
-- branch flags and actual two successor PCs; no writes to ROM or guest state.
local dstarts,dpcs,lines={},{},{}
for id,v in pairs(directs) do
 assert(not dstarts[v[1]]); dstarts[v[1]]=id
 for _,pc in ipairs({v[1],v[1]+2,v[2],v[2]+2,v[3],v[4]}) do dpcs[pc]=true end
end
local cur=nil
for pc in pairs(dpcs) do at(pc,function()
 if not active or taken then return end
 local now=net()
 if cur and pc==cur.dest then
  local v=directs[cur.id]
  assert(cur.yes or cur.jumped)
  local load=cur.loaded-cur.begin
  local cmp=cur.branch-cur.loaded
  local branch=now-cur.branch
  local page=math.floor((v[2]+2)/256)~=math.floor(v[3]/256)
  assert(branch==(cur.yes and (3+(page and 1 or 0)) or 5))
  lines[#lines+1]=('DIRECT %d %s %d %d %d %d 0 %d %d'):format(turn,cur.id,cur.begin,now,load,cmp,branch,cur.yes and 1 or 0)
  cur=nil
 end
 if dstarts[pc] then assert(not cur);cur={id=dstarts[pc],begin=now} end
 if cur then
  local v=directs[cur.id]
  if pc==v[1]+2 then cur.loaded=now end
  if pc==v[2] then
   cur.branch=now
   local ps=st()['cpu.ps']; local z=(ps&2)~=0;local c=(ps&1)~=0
   local val=({[0xd0]=not z,[0xf0]=z,[0x90]=not c,[0xb0]=c})[rd(pc)]
   assert(val~=nil);cur.yes=val;cur.dest=val and v[3] or v[4]
  elseif pc==v[2]+2 then assert(cur.yes==false);cur.jumped=true end
 end
end) end
at(gamecall+3,function()
 assert(not cur)
 if #lines>0 then emu.log(table.concat(lines,"\n"));lines={} end
end)
