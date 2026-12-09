# NES examples

These two independent VTLXX programs target NTSC NROM-256. Each source selects the target and the shared `static.chr`; neither depends on the other program or on a test fixture.

## Static display: `static.vtl`

This program draws a blue, one-tile-thick frame around a white checker pattern on a dark field. The frame covers screen pixels x=80..175 and y=88..151. It has no NMI handler, input, sprites, sound, or scrolling. It initializes the palette, all 960 visible nametable tile bytes, and all 64 attribute bytes while rendering is off. It then resets scroll, enables background rendering, and waits in a CPU-only loop. It does not update PPU registers, RAM, or tile data after displaying the image. The RESET startup wait belongs to the NES driver; this source does not repeat it.

## Animated display: `animate.vtl`

This program uses the same centered checker and the same `static.chr`. Its frame is initially NES palette index `$01` (dark blue). The registered VBlank NMI increments its private 8-bit Cell once per frame and writes only background palette entry `$3F01`. It derives the value as `(counter & $20) | $01`: the 32nd handler writes `$21` (bright blue), and the 64th writes `$01` again. The 8-bit Cell wraps at 256; the frame color continues alternating every 32 frames. A change takes about 0.53 seconds at NTSC rate, with a 64-frame cycle of about 1.07 seconds. Initialization time is outside the cycle.

The main source initializes the complete nametable, all 32 palette bytes, scroll, and the counter while rendering and NMI are disabled. It waits for VBlank, clears the PPU status/address latch, enables rendering, and enables NMI last. After that, main only idles. The handler owns the counter and the PPU for each VBlank update; main never reads that Cell or touches PPU state again. Each handler reads PPUSTATUS, writes `$3F01`, moves PPUADDR back to `$3F00` before leaving palette memory for `$2000`, and restores both scroll values to zero. This palette exit sequence follows the [NESdev PPU palette corruption workaround](https://www.nesdev.org/wiki/PPU_registers#Palette_corruption). A static instruction-cycle count is 84 cycles for the body including RTS; adding the existing 48-cycle registered wrapper/NMI entry gives about 132 cycles against roughly 2,273 NTSC VBlank cycles. The body uses fixed 8-bit Cell/bit operations and has no branch, call, wait loop, or shared scratch state.

## Build

From the repository root on Linux, with `ca65`, `ld65`, Python 3, `ffmpeg`, and the pinned `mesen-agent` v0.1.0 available:

```sh
out_dir=$(mktemp -d)
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/nes/static.vtl -o "$out_dir/static.nes"
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/nes/animate.vtl -o "$out_dir/animate.nes"
```

Each ROM is 40976 bytes: a 16-byte iNES header, 32 KiB PRG-ROM, and the exact 8 KiB CHR-ROM beside the source. Both use horizontal mirroring. The source header supplies the NES target and relative CHR path. Use new output paths because the CLI refuses to overwrite existing files.

To run a generated ROM yourself, open it in a GUI emulator supporting NTSC NROM-256, or follow the [fixture README instructions](../../tests/fixtures/nes/README.md) to obtain the pinned headless Mesen agent. The generated `.nes` is not committed.

The independent opt-in emulator checks build each source through the Cargo-selected production CLI, inspect the iNES header and embedded CHR bytes, and verify displayed pixels. The static check compares complete screenshots from 90 and 150 frames. The animation check anchors a fixed 64-frame window to the observed PPUCTRL NMI-enable frame, checks the consumed VBlank flag and initial `$01` palette phase, and verifies exactly one expected update and value on each independently scheduled frame. It also verifies palette address/value/order and all palette entries, confirms VBlank timing and scroll restoration, then captures the same ROM at the fixed NMI ordinals 1, 32, and 64. In the pinned Mesen run, the endFrame callback reports the same frame number as the VBlank update, while the agent's screenshot summary reports a final frame one greater; the test asserts this mapping for every phase and derives each capture limit from the enable frame. The test does not treat the observed absolute startup frame as a contract. Each capture uses fixed Mesen v0.1.0 RGB expectations for the frame, checker, and surrounding field; the images are not inferred by comparing them to each other. Run the opt-in checks with:

```sh
MESEN_AGENT=/path/to/release/mesen-agent \
  cargo test -p vtlxx --test nes_emulator -- --ignored --test-threads=1
```

This observes emulator behavior, not physical NES hardware.

## Recreate the shared CHR-ROM

The tiles are original and generated locally; no image download or external graphics source is used. Tile 0 is transparent to the universal backdrop, tile 1 fills the frame, tile 2 alternates palette color 2 with transparent pixels, and the other 509 tiles are zero-filled. Both examples use this unchanged asset.

```sh
python3 crates/vtlxx/examples/nes/generate_static_chr.py
```

The script writes exactly 8192 bytes to `static.chr`.

## Constraints

Both examples target NTSC NROM-256 with horizontal nametable mirroring and CHR-ROM. They are NES-only, not portable Rust or ordinary 6502 compile-run examples. The animation is a palette demonstration only: it has no controller input, audio, sprites, scrolling, or real-hardware guarantee. It uses a single fixed 8-bit update each VBlank rather than a general renderer or scheduler.
