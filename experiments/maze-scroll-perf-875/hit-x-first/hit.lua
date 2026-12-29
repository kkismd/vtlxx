-- Read-only callbacks on the formal, unmarked ROM. A unique implementation
-- of the integer predicate, independent of the VTL's byte arithmetic.
local sample,totals,coverage=nil,{},{}
local irq,interrupt=nil,0
pc(L.nmi,function() irq=cyc()-7 end)
pc(L.rti,function() interrupt=interrupt+cyc()+6-assert(irq);irq=nil end)
local function hitLive()
 local values={}
 -- Everything except owner-private potential scratch and the full-width result.
 for k in ('ABCDEFHIJKMNOSTUVXYZ'):gmatch('.') do values[#values+1]=reg(k) end
 local d=rd(L.depth);values[#values+1]=d
 for i=0,d-1 do
  values[#values+1]=rd(P.lo+i)+256*rd(P.hi+i)
 end
 return table.concat(values,',')
end
pc(P.start,function()
 assert(not sample)
 local s=st()['cpu.sp'];local caller=rd(0x101+s)+256*rd(0x102+s)+1
 local owner=caller==P.fire and 'fire' or caller==P.advance and 'advance' or 'probe'
 local tag=active and active.tag or 'probe'
 local x,y=reg('X'),reg('Y'); local expect=7;local count=0
 for i=2,4 do
  local dx=x-stor(1+i);local dy=y-(stor(48+i)%256)
  if stor(8+i)>=256 and dx>=0 and dx<8 and dy>=0 and dy<8 then
   count=count+1;if expect==7 then expect=i end
  end
 end
 sample={s=s,expect=expect,live=hitLive(),tag=tag,start=cyc()-interrupt,owner=owner}
 if count>1 then coverage.multiple=(coverage.multiple or 0)+1 end
end)
local function returnHit()
 local z=assert(sample)
 eq(reg('G'),z.expect,'hit first full-width G')
 eq(st()['cpu.sp'],z.s,'hit SP')
 eq(hitLive(),z.live,'hit caller-live Cells and stack prefix')
 local a=totals[z.tag] or {0,0,0};totals[z.tag]=a
 a[1]=a[1]+1; a[2]=a[2]+cyc()-interrupt-z.start+6; a[3]=a[3]+(z.expect~=7 and 1 or 0)
 local k=z.owner..'_'..(z.expect~=7 and 'hit' or 'miss')
 coverage[k]=(coverage[k] or 0)+1;sample=nil
end
for _,a in ipairs(P.rets) do pc(a,returnHit) end
local function printHits()
 assert(not sample)
 local lines={}
 for k,v in pairs(totals) do lines[#lines+1]='HITS '..k..' '..table.concat(v,',') end
 table.sort(lines)
 for i=1,#lines,24 do emu.log(table.concat(lines,'\n',i,math.min(i+23,#lines))) end
 for k,v in pairs(coverage) do emu.log('COVER '..k..' '..v) end
end
