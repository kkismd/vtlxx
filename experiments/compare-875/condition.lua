-- Appended to the #975 oracle: all observations outside the unchanged ROM.
local events={}
local function record(s) events[#events+1]=s end
local starts,pcs={},{}
for id,v in pairs(sites) do
 assert(not starts[v[1]]); starts[v[1]]=id
 for _,a in ipairs(v) do if a~=0 then pcs[a]=true end end
 if v[3]~=0 then pcs[v[3]+3]=true end
end
local current=nil
local function top(i)
 local p=depth+1+(rd(depth)-1-i)*2
 return rd(p)+256*rd(p+1)
end
local function signed(v) return v>=32768 and v-65536 or v end
local preds={rt_lt=function(a,b)return a<b end, rt_le=function(a,b)return a<=b end,
 rt_gt=function(a,b)return a>b end,rt_ge=function(a,b)return a>=b end,
 rt_eq=function(a,b)return a==b end,rt_ne=function(a,b)return a~=b end}
-- Cross-check the runtime-side entry census from actual 6502 JSR return addresses,
-- not inverse counts inferred from conditional entries. Check every signed result.
for name,pc in pairs(helpers) do at(pc,function()
 if not active or taken then return end
 local sp=st()['cpu.sp']; local caller=rd(0x101+sp)+256*rd(0x102+sp)-2
 assert(current and caller==sites[current.id][name=='rt_pop_condition' and 3 or 2])
 local predicate=preds[name]; local val
 if predicate then val=predicate(signed(top(1)),signed(top(0))) and 1 or 0; current.cwant=val
 else val=top(0); current.test=val~=0 and 1 or 0 end
 record(('ENTRY %d %s %s %04x %d %d'):format(turn,current.id,name,caller,net(),val))
end) end
local function close(c,now)
 local a=c.cmp or c.pop or now
 local b=c.pop or now
 record(('OBS %d %s %d %d %d %d %d %d %d'):format(turn,c.id,c.first,now,
  a-c.first,c.cmp and (b-c.cmp) or 0,c.pop and c.branch-c.pop or 0,
  c.branch and now-c.branch or 0,c.result))
 current=nil
end
for pc in pairs(pcs) do at(pc,function()
 if not active or taken then return end
 local now=net()
 if current then local c=current; local v=sites[c.id]
  if v[3]==0 and pc==v[6] then
   c.result=top(0); assert(c.cwant==c.result); close(c,now)
  elseif c.dest and pc==c.dest then close(c,now) end
 end
 if starts[pc] then assert(not current,starts[pc]); current={id=starts[pc],first=now} end
 if current then local c=current;local v=sites[c.id]
  if pc==v[2] then c.cmp=now end
  if pc==v[3] then
   c.pop=now; if c.cmp then assert(c.cwant==top(0)) end
  elseif v[3]~=0 and pc==v[3]+3 then
   c.branch=now;c.result=(st()['cpu.ps']&2)==0 and 1 or 0
   assert(c.result==c.test); c.dest=c.result==1 and v[4] or v[5]
  end
 end
end) end
at(gamecall+3,function() assert(not current); if not finished then emu.log(table.concat(events,"\n")); events={} end end)
