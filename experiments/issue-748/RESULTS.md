# Observations at baseline dc8d4784f78de38bc52adf0438a8643e8eae7e47

Seven `address_cases.py` fixtures check fixed byte sequences against the selected
map and execute the resulting drivers in flat 6502 memory. Expected values:
call A=7; labels A=1; loop/IF A=2 B=3; static A=89; storage A=B=@(3)=$1234;
indexed B=7 and $0600=7; source chunks A=3 B=2. Byte expectations include
owner forward/backward jumps, runtime helper addresses, cell ZP addresses,
literal $1234, static payload pointer, indexed base $0600 and driver order.
The separate initial fixture checks fixed MMIO $2003/$4014 and print helper.
These are selected cases, not exhaustive regression testing or NES bus testing.

The host code `$025B..$1AD3` overlaps target BSS `$0300..$050E` in CPU
address space. The compile-only host phase does not initialize target BSS;
the NES phase excludes host compiler code. A split compile-run fixture can
overwrite host code and its successful examples do not prove arbitrary return
paths safe. The current PoC's early return replaces rather than preserves the
existing frontend entry; its six-byte frontend increase is not a production
compile-only API size estimate. Existing raw product link measured CODE 7760,
RODATA 50, ZP 108, BSS 29302 bytes. Experimental target link measured CODE
1605 and RODATA 10; target BSS 527 = 512 storage + 2 RNG + 3 primitive + 10
arithmetic scratch. This includes no future adapter RAM requirements.

Static NMI calculation: hardware entry 7 + save 13 + JSR 6 + restore 16 +
RTI 6 = 48 cycles; fixture body 18 cycles includes its RTS, giving 66. The
probe measured 59 instructions cycles after preconstructing the interrupt
frame, plus 7 hardware entry cycles. Eight stack bytes are the 3-byte hardware
frame, 3 saved registers and 2-byte JSR return; callee stack use and nested
interrupts are additional. Full-program maximum stack remains unverified.

NROM-256 reserves $8800..$E7FF (24576 bytes). The arithmetic maximum to
vectors at $FFFA is 30714 bytes, leaving 6138 beyond the reservation if no
other allocations intervene. NROM-128 maximum from $8800 to mirrored vector
$BFFA is 14330 bytes; full arena link overflows by 10246. ROM lengths are
40976 and 24592 respectively, including 16-byte header and 8192-byte CHR.
The example NES RAM allocation leaves 561 bytes after ZP, hardware stack,
OAM, 527-byte runtime BSS, 128-byte attribute shadow and 64-byte staging.
These allocations and the 48-cycle count are static calculations; linker
sizes and CPU probe cycles are measurements. Host sections are not ROM inputs.
