-- Addresses come from the actual CLI ROM and its link labels.
local sequence = {
 {0x610, 0xa5}, {0x611, 0xc3}, {0x612, 0x69},
 {0x610, 0x01}, {0x611, 0x00}, {0x612, 0x5a}
}
local reset, driver, writes, calls, entered, tile = false, false, 0, 0, 0, nil
local function read(a) return emu.read(a, emu.memType.nesMemory) end
local function at(fn, addr)
 emu.addMemoryCallback(fn, emu.callbackType.exec, addr)
end
at(function(addr)
 assert(not reset, 'duplicate RESET')
 reset=true
 emu.log(string.format('RESET $%04X', addr))
end, RESET_ADDRESS)
at(function(addr)
 assert(reset and not driver, 'missing RESET or duplicate driver entry')
 driver=true
 emu.log(string.format('driver $%04X', addr))
end, DRIVER_ADDRESS)
at(function() error('unexpected NMI') end, NMI_ADDRESS)
emu.addMemoryCallback(function(_,v)
 assert((v & 0x80)==0, 'unexpected NMI enable')
end, emu.callbackType.write, 0x2000, 0x2000, emu.memType.nesMemory)

-- JSR within the generated arena, between poison and result writes, is the
-- tile call. The subsequent execution callback proves entry, not merely JSR bytes.
emu.addMemoryCallback(function(addr)
 if tile==addr then
  assert(entered<calls, 'tile entry without its observed call')
  entered=entered+1
  emu.log(string.format('tile entry %d at $%04X', entered, addr))
 end
 if writes~=3 and writes~=4 then return end
 if read(addr)~=0x20 then return end
 local target=read(addr+1)+256*read(addr+2)
 if target<0x9ffa or target>=0xfffa then return end
 assert(calls==writes-3, 'unexpected extra generated call')
 assert(not tile or target==tile, 'two result paths did not call the same tile')
 tile=target
 calls=calls+1
 emu.log(string.format('tile call %d: JSR $%04X at $%04X', calls, target, addr))
end, emu.callbackType.exec, 0x9ffa, 0xfff9)

emu.addMemoryCallback(function(addr,v)
 if not driver then return end -- RESET's RAM clear is not fixture output.
 writes=writes+1
 local want=sequence[writes]
 assert(want and addr==want[1] and v==want[2], 'poison/result/marker order or value mismatch')
 if writes>=4 then assert(entered==math.min(writes-3,2), 'result without tile entry') end
 emu.log(string.format('write $%04X=$%02X', addr, v))
end, emu.callbackType.write, 0x610, 0x612, emu.memType.nesMemory)

at(function(addr)
 assert(reset and driver and writes==6 and calls==2 and entered==2,
   'halt before complete terrain results')
 assert(emu.getState()['cpu.a']==0, 'nonzero halt status')
 assert(read(0x610)==1 and read(0x611)==0 and read(0x612)==0x5a, 'final RAM mismatch')
 emu.log(string.format('halt $%04X A=00 RAM=01,00,5A', addr))
 emu.log('VTLXX_MAZE_NES_COMPLETE')
end, HALT_ADDRESS)
