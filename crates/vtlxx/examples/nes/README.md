# NES examples

These three independent VTLXX programs target NTSC NROM-256. Each source selects the target and the shared `static.chr`; none depends on another program or on a test fixture.

Each source declares only the named integers it uses, keeping the examples independent. Register names follow the [NESdev PPU register names](https://www.nesdev.org/wiki/PPU_registers); the first controller port is called JOY1 (see [standard controller](https://www.nesdev.org/wiki/Standard_controller)). CPU register addresses and PPU memory addresses have distinct names even where their numeric values coincide.

## Static display: `static.vtl`

This program draws a blue, one-tile-thick frame around a white checker pattern on a dark field. The frame covers screen pixels x=80..175 and y=88..151. It has no NMI handler, input, sprites, sound, or scrolling. It initializes the palette, all 960 visible nametable tile bytes, and all 64 attribute bytes while rendering is off. It then resets scroll, enables background rendering, and waits in a CPU-only loop. It does not update PPU registers, RAM, or tile data after displaying the image. The RESET startup wait belongs to the NES driver; this source does not repeat it.

## Animated display: `animate.vtl`

This program uses the same centered checker and the same `static.chr`. Its frame is initially NES palette index `$01` (dark blue). The registered VBlank NMI increments its private 8-bit Cell once per frame and writes only background palette entry `$3F01`. It derives the value as `(counter & $20) | $01`: the 32nd handler writes `$21` (bright blue), and the 64th writes `$01` again. The 8-bit Cell wraps at 256; the frame color continues alternating every 32 frames. A change takes about 0.53 seconds at NTSC rate, with a 64-frame cycle of about 1.07 seconds. Initialization time is outside the cycle.

The main source initializes the complete nametable, all 32 palette bytes, scroll, and the counter while rendering and NMI are disabled. It waits for VBlank, clears the PPU status/address latch, enables rendering, and enables NMI last. After that, main only idles. The handler owns the counter and the PPU for each VBlank update; main never reads that Cell or touches PPU state again. Each handler reads PPUSTATUS, writes `$3F01`, moves PPUADDR back to `$3F00` before leaving palette memory for `$2000`, and restores both scroll values to zero. This palette exit sequence follows the [NESdev PPU palette corruption workaround](https://www.nesdev.org/wiki/PPU_registers#Palette_corruption). A static instruction-cycle count is 84 cycles for the body including RTS; adding the existing 48-cycle registered wrapper/NMI entry gives about 132 cycles against roughly 2,273 NTSC VBlank cycles. The body uses fixed 8-bit Cell/bit operations and has no branch, call, wait loop, or shared scratch state.

## Controller movement: `controller.vtl`

The standard first-player D-pad moves one bright 8×8 sprite over a dark, single-color background. The sprite starts at screen coordinate `(128,112)`. Holding a direction moves it one pixel on each NMI frame; releasing all buttons stops it. Diagonal input changes both axes on each frame. Opposing directions on the same axis cancel in the coordinate expression.

The source keeps relative X and Y coordinates in the range `0..127`, initially `(64,48)`. For 0/1 direction values, it applies `X=(X+Right-Left)&127` and `Y=(Y+Down-Up)&127` once per frame. The displayed top-left coordinate is `(64+X,64+Y)`, so every position stays visible and the whole sprite remains on screen. Reaching either end wraps to the other end; the visible top-left range on both axes is `64..191`. This deliberately uses a fixed visible region instead of a screen-edge clamp.

Each NMI writes `$4016` high then low and reads the standard serial order A, B, Select, Start, Up, Down, Left, Right. The first four reads are consumed; each direction read is masked to D0 before it is stored. The handler updates the relative coordinates, changes only sprite 0's Y/X bytes in the reserved OAM shadow, resets OAMADDR, then transfers the complete 256-byte shadow with DMA from page `$02`. The OAM Y byte is one less than the displayed Y coordinate. Main initializes all name-table and palette bytes, sprite 0 and its initial DMA while rendering is off. After writing the 32 palette bytes, it sets PPUADDR to `$2000` to leave the palette mirror before setting scroll or enabling rendering. The initial DMA and the per-frame DMA use fixed absolute 8-bit MMIO stores. Main enables rendering and then NMI last. Once NMI is enabled, it alone owns the coordinate Cells, OAM shadow, controller, and PPU; main only waits. The existing `static.chr` is reused unchanged: tile 1 supplies the solid sprite, while tile 0 leaves the dark universal backdrop visible. No second player, buttons outside the D-pad, sound, collisions, scrolling, acceleration, or real-hardware guarantee is included.

The fixed NMI body plus RTS is 170 cycles in the generated instruction sequence. With the existing 48-cycle registered wrapper/NMI entry and 513/514-cycle OAM DMA, the static total is 731/732 cycles, below roughly 2,273 NTSC VBlank CPU cycles. The emulator check also verifies that every DMA starts and completes during the same VBlank. These cycle values are a static estimate for the generated code, not a hardware measurement.

## Build

From the repository root on Linux, with `ca65`, `ld65`, Python 3, `ffmpeg`, and the pinned `mesen-agent` v0.1.0 available:

```sh
out_dir=$(mktemp -d)
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/nes/static.vtl -o "$out_dir/static.nes"
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/nes/animate.vtl -o "$out_dir/animate.nes"
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/nes/controller.vtl -o "$out_dir/controller.nes"
```

Each ROM is 40976 bytes: a 16-byte iNES header, 32 KiB PRG-ROM, and the exact 8 KiB CHR-ROM beside the source. All three use horizontal mirroring. The source header supplies the NES target and relative CHR path. Use new output paths because the CLI refuses to overwrite existing files.

To run a generated ROM yourself, open `static.nes`, `animate.nes`, or `controller.nes` from the output directory in a GUI emulator supporting NTSC NROM-256. The controller ROM responds to the first player's D-pad. Alternatively, follow the [fixture README instructions](../../tests/fixtures/nes/README.md) to obtain the pinned headless Mesen agent. The generated `.nes` is not committed.

The independent opt-in emulator checks build each source through the Cargo-selected production CLI, inspect the iNES header and embedded CHR bytes, and verify displayed pixels. The static check compares complete screenshots from 90 and 150 frames. The animation check anchors a fixed 64-frame window to the observed PPUCTRL NMI-enable frame, checks the consumed VBlank flag and initial `$01` palette phase, and verifies exactly one expected update and value on each independently scheduled frame. It also verifies palette address/value/order and all palette entries, confirms VBlank timing and scroll restoration, then captures the same ROM at the fixed NMI ordinals 1, 32, and 64. In the pinned Mesen run, the endFrame callback reports the same frame number as the VBlank update, while the agent's screenshot summary reports a final frame one greater; the test asserts this mapping for every phase and derives each capture limit from the enable frame. The test does not treat the observed absolute startup frame as a contract. Each capture uses fixed Mesen v0.1.0 RGB expectations for the frame, checker, and surrounding field; the images are not inferred by comparing them to each other.

The controller check first runs without input to discover the actual NMI-enable frame, then schedules its input six frames later. It observes a continuous OAM result for each planned frame, the strobe and eight `$4016` reads, all 256 DMA writes and completion inside VBlank, and the released frames. It checks an independent expected OAM position for no input, Right long enough to wrap, Left, Up, Down, and Right+Down. Since the Mesen read callback reports open-bus bits rather than the controller's returned D0, the test also disassembles the production ROM's NMI body and verifies the eight `$4016` loads, strobe order, and four `AND #$01` masks. Initial and post-wrap screenshots are checked against fixed RGB values and positions, including the old location and pixels immediately outside the sprite. The initial controller-read frame and the completed OAM observation are one frame apart in this agent; the Lua check asserts that mapping while deriving all schedules from the independently observed enable frame. Run all five opt-in NES checks with:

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
