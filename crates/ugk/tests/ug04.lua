-- Run against the packaged ROM. The only changes to emulation outside the ROM
-- are controller input and the explicit reset in the restart scenario.
local mem=emu.memType.nesMemory
local function ram(i) return emu.read(i,emu.memType.nesInternalRam) end
local function oam(i) return emu.read(i,emu.memType.nesSpriteRam) end
local function tile(i) return emu.read(i,emu.memType.nesNametableRam) end
local function stamp()
  local s=emu.getState()
  return s["cpu.cycleCount"],s["ppu.frameCount"],s["ppu.scanline"],s["ppu.cycle"]
end
local function time() local c=stamp(); return c end
local function report(tag)
  local c,f,y,d=stamp()
  emu.log(string.format("%s %d %d %d %d",tag,c,f,y,d))
end
local enabled,stopped=false,false
local reset_run=__RESET_RUN__
local reset_done=false
local stop_frame,stop_writes,halt_visits=0,{},0
local last_status,last_mask=-100,0
local blank,smin=0,255
local entered_wait,foreground=0,0
local dma,reads,serial=nil,0,0
local consume_bus={}
local in_nmi,strobe=false,0
local init_dma,ready_clear=0,false
local oldY,oldX,oldL,oldH=111,96,1,2
local consuming=false
local n=0
local last_ppu,start,previous,wake,phase_event=0,0,0,0,0
local function check_oam(y,x)
  for i=0,255 do
    local v=(i%4==0 and 255 or 0)
    if i==0 then v=y elseif i==1 then v=3 elseif i==3 then v=x end
    assert(oam(i)==v, "visible OAM does not match published payload")
  end
end
local function display()
  assert(tile(0x18c)==oldL and tile(0x18d)==oldH and tile(0x3d3)==0,
         "visible background differs from published pair")
  check_oam(oldY,oldX)
end
local function deadline()
  local c,f,y,d=stamp()
  assert((y==241 and d>1) or (y>=242 and y<=260),"PPU deadline")
  last_ppu=c
  blank=((261-y)*341+1-d)//3
end
local function io(a,v)
  if in_nmi and (a==0x2003 or a==0x2005 or a==0x2006 or a==0x2007 or a==0x4014) then
    table.insert(consume_bus,string.format("%04X:%02X",a,v))
  end
  if a==0x2001 then last_mask=v end
  if stopped and (a==0x2000 or a==0x2001 or a==0x4010 or a==0x4015 or a==0x4017) then
    table.insert(stop_writes,string.format("%04X:%02X",a,v))
  end
  if a==0x2000 and v==0x80 then
    assert(not enabled,"second enable")
    assert(init_dma==256,"initial full DMA")
    assert(time()-last_status<=20 and last_mask==0x1e,"clear stale status before enabling NMI")
    for i=0,1023 do
      local want=(i==0x18c and 1) or (i==0x18d and 2) or 0
      assert(tile(i)==want,"initial nametable or attributes")
    end
    assert(emu.read(1,emu.memType.nesPaletteRam)==0x16 and emu.read(17,emu.memType.nesPaletteRam)==0x19,"palette setup")
    assert(ram(0x302)==0 and ram(0x304)==0,"explicit initialization missing")
    display()
    enabled=true
    report("BOOT")
    return
  end
  if a==0x4016 then
    if v==1 then
      assert(in_nmi and strobe==0,"latch owner")
      strobe=1
    else
      assert(v==0 and strobe==1,"latch order")
      strobe=2;reads=0;serial=0
    end
  elseif a==0x4014 then
    assert(v==2,"DMA page")
    if enabled then assert(in_nmi and consuming,"DMA on unpublished payload");deadline() end
    dma=0
  elseif a==0x2004 and dma~=nil then
    dma=dma+1
    if dma==256 then
      if not enabled then init_dma=dma else deadline() end
      dma=nil
    end
  elseif enabled and (a==0x2003 or a==0x2005 or a==0x2006 or a==0x2007) then
    assert(in_nmi and consuming,"PPU write on unpublished payload")
    deadline()
  elseif enabled and a==0x2000 and v==0 then
    assert(ram(0)==1,"termination without busy")
    stopped=true;stop_frame=emu.getState()['ppu.frameCount'];stop_writes={'2000:00'};report('STOP')
  elseif enabled and a>=0x4000 and a<=0x4015 and a~=0x4014 then
    emu.log(string.format("APU %04X %02X",a,v))
  end
end
emu.addMemoryCallback(io,emu.callbackType.write,0x2000,0x4017,mem)
emu.addMemoryCallback(function(a,v)
  assert(in_nmi and strobe==2 and reads<8,"pad read count/order")
  reads=reads+1
  serial=((serial<<1)|(v&1))&255
end,emu.callbackType.read,0x4016,0x4016,mem)
emu.addMemoryCallback(function(a,v)
  if not enabled then return end
  if a==0x303 then
    assert(in_nmi and reads==8 and strobe==2,"eight pad reads")
    assert(v==serial,"button bit order")
    strobe=0
  elseif a==0x302 then
    if v==1 then
      assert(not in_nmi and ram(0x304)==2 and ram(0x300)==2 and ram(0x301)==1
          and ram(0x200)==119 and (ram(0x203)==120 or ram(0x203)==144),"early publication")
    else
      assert(in_nmi and consuming and dma==nil,"premature ready clear")
      assert(table.concat(consume_bus,",")=="2006:21,2006:8C,2007:02,2007:01,2003:00,4014:02,2005:00,2005:00",
             "consumption MMIO values/order")
      oldL,oldH=2,1;oldY,oldX=119,ram(0x203)
      display();ready_clear=true
    end
  elseif a==0x304 then
    assert(not in_nmi and wake>0,"foreground before fresh NMI")
    phase_event=time()
  end
end,emu.callbackType.write,0x302,0x304,mem)
emu.addMemoryCallback(function()
  if enabled then
    assert(not in_nmi and ram(0x302)==0 and foreground>start,"write to payload without ownership")
  end
end,emu.callbackType.write,0x200,0x301,mem)
local function word(addr) return emu.read(addr,mem)|(emu.read(addr+1,mem)<<8) end
local vector=word(0xfffa)
emu.addMemoryCallback(function()
  if not enabled then return end
  assert(not in_nmi and not stopped,"unexpected NMI")
  display()
  if n==1 then
    assert(ram(0x304)==1 and ram(0x302)==0 and ram(0x300)==2 and ram(0x301)==1 and ram(0x200)==119 and ram(0x203)==96,"partial stage missing")
  end
  in_nmi=true;n=n+1;consuming=ram(0x302)==1;ready_clear=false
  last_ppu=0;previous=start;start=time()
  consume_bus={}
  if previous>0 then assert(start-previous>29000 and start-previous<30000,"unexpected NMI interval") end
  report(string.format("ENTRY %d %d %d",n,ram(0x302),ram(0x304)))
end,emu.callbackType.exec,vector,vector,mem)
emu.addMemoryCallback(function(a,v)
  if enabled and v==1 then
    assert(in_nmi and strobe==0 and reads==8,"notification before input")
    assert(not consuming or ready_clear,"notification before ready clear")
    display();wake=time()
    emu.log(string.format("NOTIFY %d %d %d %d %d",n,serial,wake-start,last_ppu==0 and 0 or last_ppu-start,phase_event))
  end
end,emu.callbackType.write,1,1,mem)
emu.addMemoryCallback(function() last_status=time() end,emu.callbackType.read,0x2002,0x2002,mem)
-- These sites belong to the accepted fixed runtime; reject a stale observation map.
assert(emu.read(0x814e,mem)==0x40 and emu.read(0x8158,mem)==0x60 and emu.read(0x811a,mem)==0x4c,"runtime sites")
emu.addMemoryCallback(function()
  if not enabled then return end
  assert(in_nmi and wake>=start,"missing notification before RTI")
  in_nmi=false
  local sp=emu.getState()['cpu.sp']; smin=math.min(smin,sp)
  emu.log(string.format("RTI %d %d %d %d",n,time()+6-start,consuming and blank or -1,smin))
end,emu.callbackType.exec,0x814e,0x814e,mem)
emu.addMemoryCallback(function()
  if in_nmi then smin=math.min(smin,emu.getState()['cpu.sp']) end
end,emu.callbackType.exec,word(0x813b),word(0x813b),mem)
emu.addMemoryCallback(function()
  if foreground>0 then emu.log(string.format("FG %d %d",n,time()-foreground)) end
  entered_wait=time()
end,emu.callbackType.exec,0x8150,0x8150,mem)
emu.addMemoryCallback(function()
  assert(not in_nmi and entered_wait<start and time()>wake,"stale wait return")
  foreground=time()+6
end,emu.callbackType.exec,0x8158,0x8158,mem)

emu.addMemoryCallback(function() if stopped then halt_visits=halt_visits+1 end end,
    emu.callbackType.exec,0x811a,0x811a,mem)
emu.addEventCallback(function()
  if stopped and emu.getState()['ppu.frameCount']>=stop_frame+2 then
    assert(halt_visits>100,'terminal loop not retained')
    report('HALT')
    assert(table.concat(stop_writes,",")=="2000:00,2001:00,4010:00,4015:00,4017:40","shutdown sequence")
    if reset_run and not reset_done then
      report("RESTART")
      enabled=false; stopped=false; reset_done=true; n=0
      init_dma=0; dma=nil; last_status=-100; oldY,oldX,oldL,oldH=111,96,1,2
      foreground=0; start=0; wake=0; phase_event=0; halt_visits=0
      emu.reset()
    end
  end
end,emu.eventType.endFrame)
