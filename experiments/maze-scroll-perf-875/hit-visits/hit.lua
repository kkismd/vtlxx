-- Host-only callbacks. No writes to CPU/PPU memory. Observe original X/Y
-- instruction spans; exclude interrupt entry, handler and RTI from their cost.
local calls, visits, counts, sample, visit = {}, {}, {}, nil, nil
local interrupt, irqCycles = nil, 0
pc(L.nmi,function() interrupt=cyc()-7 end)
pc(L.rti,function() irqCycles=irqCycles+cyc()+6-assert(interrupt);interrupt=nil end)
local function now() return cyc()-irqCycles end
pc(P.start,function()
 if not active or not selected[active.tag] then return end
 assert(not sample)
 local tag=active.tag
 counts[tag]=(counts[tag] or 0)+1
 local x,y=reg('X'),reg('Y')
 local expected,order=7,{}
 for i=2,4 do
  if stor(8+i)>=256 then
   order[#order+1]=i
   local dx,dy=x-stor(1+i),y-(stor(48+i)&255)
   if dx>=0 and dx<8 and dy>=0 and dy<8 then expected=i;break end
  end
 end
 sample={tag=tag,id=counts[tag],x=x,y=y,order=order,n=0,g=expected}
end)
pc(P.x,function()
 if not sample then return end
 assert(not visit)
 local s=sample;local i=reg('L')&255;s.n=s.n+1
 eq(i,s.order[s.n],'active enemy scan')
 visit={id=i,ex=stor(1+i),ey=stor(48+i)&255,start=now()}
end)
pc(P.y,function()
 if not sample then return end
 local v=assert(visit);v.middle=now()
end)
local function closeVisit()
 if not visit then return end -- inactive enemy
 local v,s=visit,sample
 local dx,dy=s.x-v.ex,s.y-v.ey
 local x,y=dx>=0 and dx<8,dy>=0 and dy<8
 eq(v.middle~=nil,x,'actual Y predicate entered iff true full-width X')
 local stop=now()
 visits[#visits+1]=table.concat({s.tag,s.id,s.n,v.id,s.x,s.y,v.ex,v.ey,
   (dx&255)<8 and 1 or 0,x and 1 or 0,y and 1 or 0,x and y and 1 or 0,
   (v.middle or stop)-v.start,v.middle and stop-v.middle or 0},',')
 visit=nil
end
pc(P.inc,closeVisit)
pc(P.found,closeVisit)
local function doneHit(early)
 if not sample then return end
 local s=sample
 assert(not visit)
 eq(reg('G'),s.g,'first matching enemy or 7')
 eq(early,s.g~=7,'return site')
 eq(reg('X'),s.x,'preserved X');eq(reg('Y'),s.y,'preserved Y')
 eq(s.n,#s.order,'all expected active visits')
 calls[#calls+1]=table.concat({s.tag,s.id,s.x,s.y,s.n,s.g,early and 1 or 0},',')
 sample=nil
end
pc(P.early,function() doneHit(true) end)
pc(P.last,function() doneHit(false) end)
local function printHits()
 assert(not sample and not visit)
 emu.log('HIT_VISIT '..table.concat(visits,'\nHIT_VISIT '))
 emu.log('HIT_CALL '..table.concat(calls,'\nHIT_CALL '))
end
