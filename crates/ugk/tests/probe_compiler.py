"""Independent execution of a compiler image on a py65 NMOS CPU."""
from py65.devices.mpu6502 import MPU


class Ports(list):
    def __init__(self, image, source):
        super().__init__([0] * 65536)
        self[0x4000:0x4000 + len(image)] = image
        self[0x3F00:0x3F02] = len(source).to_bytes(2, 'little')
        self.source = iter(source)

    def __getitem__(self, addr):
        if addr == 0x3F02:
            return next(self.source)
        return super().__getitem__(addr)


def compile_image(image, source, status, memory_type=Ports):
    mem = memory_type(image, source)
    cpu = MPU(memory=mem, pc=0x4000)
    low = 255
    while not mem[0x3F03]:
        cpu.step()
        low = min(low, cpu.sp)
        assert cpu.processorCycles < 100_000_000
    assert mem[0x3F03] == status
    print(f'{len(source)} source B: status={status:02x}, compiler cycles={cpu.processorCycles}, '
          f'min SP=${low:02X} ({255-low} B)')
    return mem
