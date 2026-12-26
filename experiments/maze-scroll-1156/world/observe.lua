-- CASES, ENTRIES, RETURNS and BANKS are resolved by verify.py from this ROM.
local mem = emu.memType.nesInternalRam
local function byte(a) return emu.read(a, mem) end
local function addr(k) return 33+2*(k:byte()-65) end
local function get(k) local a=addr(k); return byte(a)+256*byte(a+1) end
local function put(k,v)
  local a=addr(k); emu.write(a,v%256,mem); emu.write(a+1,v//256,mem)
end
local function time() return emu.getState()["cpu.cycleCount"] end
local function hook(t,a,f,b) emu.addMemoryCallback(f,emu.callbackType[t],a,b or a) end
local index,cur,way = 0,nil,0
local frames,stats,peak,lowest = {},{},0,512
local kpeak,klow=0,512
local stable={tile="WV",move="K",option="DXYIJKM",choose="XYIJK",step="IJK"}
local called,reads,origin,done = {},0,{},false
local function selected(tag)
  return tag:sub(1,6)=="local_" or tag:match("^seam_move_25[56]_1_") or tag:match("^seam_move_51[12]_1_")
end
local function eq(v,w,msg)
  assert(v==w,string.format("%s: %s got %d expected %d",cur and cur[1] or "setup",msg,v,w))
end
local function prefix()
  eq(byte(0),2,"value stack depth")
  eq(byte(1)+256*byte(17),4660,"prefix 1"); eq(byte(2)+256*byte(18),65536-1234,"prefix 2")
end
for pc,name in pairs(ENTRIES) do
  hook("exec",pc,function()
    if not cur then return end
    called[name]=(called[name] or 0)+1
    local sp=emu.getState()["cpu.sp"]
    local ret=1+byte(257+sp)+256*byte(258+sp)
    local saved={}
    for k in stable[name]:gmatch(".") do saved[k]=get(k) end
    local depth=byte(0)
    kpeak=math.max(kpeak,depth)
    local keep=depth-(name=="move" and 3 or 0)
    local prefix={}
    for j=1,keep do prefix[j]=byte(j)+256*byte(16+j) end
    frames[#frames+1]={name,time(),ret,saved,depth,prefix}
  end)
end
for _,pc in ipairs(RETURNS) do
  hook("exec",pc,function()
    local f=frames[#frames]
    if f and pc==f[3] then
      local key=f[1]; local cost=time()-f[2]; frames[#frames]=nil
      for k,w in pairs(f[4]) do eq(get(k),w,key.." preserved "..k) end
      eq(byte(0),f[5],key.." return depth")
      for j,w in ipairs(f[6]) do eq(byte(j)+256*byte(16+j),w,key.." return prefix") end
      local s=stats[key] or {0,99999999,0}; stats[key]=s
      s[1]=s[1]+1; s[2]=math.min(s[2],cost); s[3]=math.max(s[3],cost)
      if #frames==0 and cur and selected(cur[1]) then
        emu.log(string.format("LOCAL %s %s %d",cur[1],key,cost))
      end
    end
  end)
end
for _,b in ipairs(BANKS) do hook("read",b,function() if cur then reads=reads+1 end end,b+255) end
hook("write",0,function(_,v) if cur then peak=math.max(peak,v); if #frames>0 then kpeak=math.max(kpeak,v) end end end)
hook("write",0x100,function(a) if cur then lowest=math.min(lowest,a); if #frames>0 then klow=math.min(klow,a) end end end,0x1ff)
hook("write",0x300,function() assert(not cur,"kernel wrote storage") end,0x4ff)
hook("write",0x601,function(_,v)
  if v~=179 then return end
  way=way+1
  local x=way<=16 and 20 or way<=736 and 20+way-16 or 740-(way-736)
  local y=way<=16 and 196-way or 180
  eq(get("L"),way,"ordinal"); eq(get("X"),x,"continuous X")
  eq(get("Y"),y,"continuous Y"); eq(get("S"),1,"continuous success")
  prefix()
end)
local writable={T="T",M="DXYSPQVWT",C="DNOPQMWVRT",S="ABCHGEFXYDNOPQMWVRT",W="LDXYSPQVWT"}
local mask={writable.T,writable.M,writable.C,writable.S,writable.W}
hook("write",0x600,function(_,v)
  if v==177 then
    prefix(); index=index+1; cur=CASES[index]; called={}; reads=0
    if not cur then put("Z",0); return end
    for i=65,90 do local k=string.char(i); put(k,0x7370+i) end
    for k,w in pairs(cur[3]) do put(k,w) end
    put("Z",cur[2])
    for i=65,90 do local k=string.char(i); origin[k]=get(k) end
  elseif v==178 then
    eq(#frames,0,"unreturned kernel call"); prefix()
    for k,w in pairs(cur[4]) do eq(get(k),w,k) end
    for k,w in pairs(origin) do if not mask[cur[2]]:find(k,1,true) then eq(get(k),w,"preserved "..k) end end
    if cur[2]==1 and #BANKS>0 then
      local x,y=cur[3].W,cur[3].V
      eq(reads,(x<768 and y<224) and 1 or 0,"static payload reads")
    end
    if cur[2]==4 and cur[3].H~=0 then eq(called.tile or 0,0,"in-segment terrain calls") end
    if cur[2]==5 then eq(way,1456,"route length"); eq(called.move,1456,"route move calls") end
    if selected(cur[1]) or cur[2]==5 then
      local counts={}
      for _,k in ipairs({"tile","move","option","choose","step"}) do
        counts[#counts+1]=k..":"..(called[k] or 0)
      end
      emu.log("COUNT "..cur[1].." "..table.concat(counts,","))
    end
    cur=nil
  elseif v==180 then
    assert(not done and index==#CASES+1); done=true
    for _,k in ipairs({"tile","move","option","choose","step"}) do
      local s=assert(stats[k]); emu.log(string.format("TOTAL %s %d %d %d",k,s[1],s[2],s[3]))
    end
    emu.log(string.format("RESOURCE fixture=%d/%04X kernel=%d/%04X",peak,lowest,kpeak,klow))
    emu.log("VTLXX_WORLD_COMPLETE")
  end
end)
