local mem=emu.memType.nesInternalRam
local function read(a) return emu.read(a,mem) end
local function write(a,v) emu.write(a,v,mem) end
local function reg(k) return 33+2*(k:byte()-65) end
local function get(k) local a=reg(k);return read(a)+read(a+1)*256 end
local function put(k,v) local a=reg(k);write(a,v%256);write(a+1,v//256) end
local function hook(t,a,b,f) emu.addMemoryCallback(f,emu.callbackType[t],a,b) end
local function time() return emu.getState()['cpu.cycleCount'] end
local current=nil
local nativeCount,nativeMin,nativeMax=0,10000000,0
local function eq(a,b,what) assert(a==b,string.format('%s: %s got %s expected %s',current and current[1] or 'fixture',what,tostring(a),tostring(b))) end
local function prefix()
  eq(read(0),2,'stack depth');eq(read(1)+256*read(17),4660,'prefix1');eq(read(2)+256*read(18),65536-1234,'prefix2')
end
local function guard(i) return (i*293+0x71ac)%65536 end
local own={}
for _,i in ipairs(OWN) do own[i]=true end
local peak,lowest,index,done=0,512,0,false
local chain,counts,costs={},{},{}
local protected={nearest="ABCHK",hit="XYKDNFE",overlap="KPQFG",fire="FEKJU",move="ZC",step="KIJ"}
local consume={game=1,move=3,shots=2,overlap=1,resolve=2}
local produce={move=3,decide=1,sight=1,overlap=1}
local function value(i) return read(i)+256*read(16+i) end
for pc,name in pairs(ENTRIES) do
  hook('exec',pc,pc,function()
    if not current then return end
    local sp=emu.getState()['cpu.sp']
    local active=chain[#chain]; if active and active[1]==name and active[7]==sp then return end
    local p={};local d=read(0)
    for j=1,d-(consume[name] or 0) do p[j]=value(j) end
    local keep={}
    for k in (protected[name] or ''):gmatch('.') do keep[k]=get(k) end
    chain[#chain+1]={name,time(),1+read(257+sp)+read(258+sp)*256,d,p,keep,sp}
  end)
end
for _,pc in ipairs(RETURNS) do
  hook('exec',pc,pc,function()
    local f=chain[#chain]
    if f and pc==f[3] then
      local k=f[1]
      for j,v in ipairs(f[5]) do eq(value(j),v,k..' prefix '..j) end
      for r,v in pairs(f[6]) do eq(get(r),v,k..' preserves '..r) end
      eq(read(0),f[4]-(consume[k] or 0)+(produce[k] or 0),k..' depth')
      counts[k]=(counts[k] or 0)+1;costs[k]=(costs[k] or 0)+time()-f[2]
      chain[#chain]=nil
    end
  end)
end
hook('write',0,0,function(_,v) if current then peak=math.max(peak,v) end end)
hook('write',0x100,0x1ff,function(a) if current then lowest=math.min(lowest,a) end end)
local sampleReads,sampleStrobes,strobed,lastVal=0,0,false,0
hook('write',0x4016,0x4016,function(_,v)
  if current then
    if v%2==1 then assert(not strobed);strobed=true
    else assert(strobed);strobed=false;sampleStrobes=sampleStrobes+1 end
  end
end)
hook('read',0x4016,0x4016,function() if current then sampleReads=sampleReads+1 end end)
local buttons={'a','b','select','start','up','down','left','right'}
emu.addEventCallback(function()
  local t={}
  for i,k in ipairs(buttons) do t[k]=(lastVal & (1<<(i-1)))~=0 end
  emu.setInput(t,0)
end,emu.eventType.inputPolled)
hook('write',0x300,0x4ff,function(a)
  if current then assert(own[a%256],'non-owned storage write '..a) end
end)
local function parse(txt,i) return tonumber(txt:sub(4*i-3,4*i),16) end
hook('write',0x600,0x600,function(_,v)
  if v==177 then
    prefix();assert(not current and not done);index=index+1
    local row=CASES[index];if not row then put('Z',0);return end
    if index==1 then
      for i=0,255 do if not own[i] then local g=guard(i);write(0x300+i,g%256);write(0x400+i,g//256) end end
    end
    if #row[4]>0 then
      for j,i in ipairs(OWN) do local n=parse(row[4],j);write(0x300+i,n%256);write(0x400+i,n//256) end
    end
    current=row;counts={};costs={};sampleReads=0;sampleStrobes=0;strobed=false
    for k,w in pairs(row[3]) do if k=='pad' then lastVal=w else put(k,w) end end
    put('Z',row[2]);return
  end
  if v==178 then
    if #chain>0 then for _,f in ipairs(chain) do emu.log(string.format('pending %s to %04x',f[1],f[3])) end end
    prefix();eq(#chain,0,'unreturned call')
    for j,i in ipairs(OWN) do eq(read(0x300+i)+read(0x400+i)*256,parse(current[5],j),'storage '..i) end
    for c=65,90 do local k=string.char(c);local w=current[6][k];if w~=nil then eq(get(k),w,k) end end
    local samples=(current[2]==1 or (counts.game or 0)>0) and 1 or 0
    eq(sampleStrobes,samples,'pad strobes');eq(sampleReads,8*samples,'pad reads')
    if current[1]:match('^native_%d+$') and costs.game then
      nativeCount=nativeCount+1;nativeMin=math.min(nativeMin,costs.game);nativeMax=math.max(nativeMax,costs.game)
    end
    if current[1]:match('^local_') or current[1]:match('^seam_tick') then
      local fields={}
      for _,k in ipairs(NAMES) do if counts[k] then fields[#fields+1]=k..':'..counts[k]..':'..costs[k] end end
      emu.log('COST '..current[1]..' '..table.concat(fields,','))
    end
    current=nil;return
  end
  if v==180 then
    assert(not done and not current and index==#CASES+1);done=true
    for i=0,255 do if not own[i] then eq(read(0x300+i)+read(0x400+i)*256,guard(i),'guard '..i) end end
    if nativeCount>0 then emu.log(string.format('NATURAL %d %d %d',nativeCount,nativeMin,nativeMax)) end
    emu.log(string.format('RESOURCE %d %04x',peak,lowest));emu.log('VTLXX_GAME_COMPLETE')
  end
end)
