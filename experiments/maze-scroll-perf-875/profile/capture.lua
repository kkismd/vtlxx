-- Only selected tick windows are traced; the G3 state/PPU oracle remains active.
-- Stored in a temp file only. PC delta includes branch/page costs. The NMI
-- entry's 7-cycle interrupt acceptance is split off the preceding interval.
local traced,traceTag,prevPC,prevTime=nil,nil,nil,nil
local chunks,chunk,events={},{},{}
local function flush()
 if #chunk>0 then chunks[#chunks+1]='PC '..traceTag..' '..table.concat(chunk);chunk={} end
end
local function emit(now)
 if prevPC then
  local delta=now-prevTime
  if delta~=0 then
   assert(delta>=2 and delta<4096, 'unexpected opcode interval '..delta)
   chunk[#chunk+1]=('%04x%03x'):format(prevPC,delta)
   if #chunk>=480 then flush() end
  end
 end
end
local function code(a)
 if not traced then return end
 local now=cyc()
 emit(now);prevPC=a;prevTime=now
 if a==hitX then
  local i=reg('L')%256;local x,y=reg('X'),reg('Y')%256
  local ex,ey=stor(1+i),stor(48+i)
  events[#events+1]=('HIT %s %d %d %d %d %d'):format(traceTag,i,x,y,ex,ey)
 end
end
local function profStart(tag,t)
 if not selected[tag] then return end
 traceTag=tag;traced=true;prevPC=L.entry.tick;prevTime=t
end
hook('exec',0x8000,0xffff,code)
local function profFinish(t)
 if not traced then return end
 emit(t);flush()
 prevPC=nil;traced=nil
end
local function profLog()
 for _,line in ipairs(chunks) do emu.log(line) end
 for _,line in ipairs(events) do emu.log(line) end
end
