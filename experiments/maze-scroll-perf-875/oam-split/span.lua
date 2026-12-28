-- Host-only probes at entry/exit of the full 25-byte difference; no guest writes.
local current, resume, samples, total, witnesses=nil,nil,{},0,{}
local function keep()
 local a={}
 for i=0,51 do if i~=46 and i~=47 then a[#a+1]=rd(L.spbase+i) end end
 local d=rd(L.depth);a[#a+1]=d
 for i=0,d-1 do a[#a+1]=rd(stackLo+i);a[#a+1]=rd(stackHi+i) end
 return string.char(table.unpack(a))
end
pc(site,function()
 assert(active and not current)
 local index=rd(L.spbase+2);local x,k=stor(index),reg('K')
 current={k=k,w=x,idx=index,expected=(x-k)&65535,tag=active.tag,
          start=cyc(),stack=st()['cpu.sp'],preserved=keep(),irq=0}
end)
if split then pc(site+12,function() eq(reg('X'),current.w,'first statement full-width result') end) end
hook('write',0x200,0x4ff,function(a) assert(not current,'storage or OAM write within difference') end)
pc(L.nmi,function() if current then assert(not resume);resume=cyc()-7 end end)
pc(L.rti,function() if resume then current.irq=current.irq+cyc()+6-resume;resume=nil end end)
pc(site+25,function()
 local s=assert(current);current=nil
 eq(reg('X'),s.expected,'full difference');eq(keep(),s.preserved,'other Cells/live stack')
 eq(st()['cpu.sp'],s.stack,'hardware stack balanced')
 local cost=cyc()-s.start-s.irq
 eq(cost,split and 37 or 319,'exclusive difference cycles')
 local t=samples[s.tag] or {0,0};samples[s.tag]=t
 t[1]=t[1]+1;t[2]=t[2]+cost;total=total+1
 local signed=(s.expected+32768)%65536-32768
 local function remember(key)
   if not witnesses[key] then witnesses[key]=table.concat({s.idx,s.w,s.k,signed},',') end
 end
 if signed==-1 or signed==0 or signed==255 or signed==256 then remember(tostring(signed)) end
 if s.w%256<s.k%256 then remember('borrow') end
 if s.w>=256 and s.k~=0 then remember('high') end
 -- Low-only (zero extended) and no-borrow hybrid must be distinguishable.
 if (s.expected&255)~=s.expected then remember('low-only') end
 if (((s.w//256-s.k//256)*256+(s.expected&255))&65535)~=s.expected then remember('no-borrow') end
end)
local function logSpans()
 assert(not current and not resume)
 local lines={}
 for tag,t in pairs(samples) do lines[#lines+1]='SPAN '..tag..' '..table.concat(t,',') end
 table.sort(lines);emu.log(table.concat(lines,'\n'))
 for key,t in pairs(witnesses) do emu.log('WITNESS '..key..' '..t) end
end
