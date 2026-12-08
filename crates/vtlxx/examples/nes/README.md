# NES static display example

`static.vtl` is a NES-only VTLXX program. It draws a blue, one-tile-thick frame around a white checker pattern, centered on a dark background. The frame covers screen pixels x=80..175 and y=88..151. The remaining screen uses the dark background color. It has no NMI handler, input, sprites, sound, or scrolling.

The program turns rendering off while it initializes the palette, all 960 visible nametable tile bytes, and all 64 attribute bytes. It then resets scroll, enables background rendering, and waits in a CPU-only loop. It does not update PPU registers, RAM, or tile data after displaying the image. The RESET startup wait belongs to the NES driver; this source does not repeat it.

## Build and run

From the repository root on Linux, with `ca65`, `ld65`, Python 3, `ffmpeg`, and the pinned `mesen-agent` v0.1.0 available:

```sh
out_dir=$(mktemp -d)
cargo run -p vtlxx --bin vtlxx6502 -- \
  crates/vtlxx/examples/nes/static.vtl -o "$out_dir/static.nes"
MESEN_AGENT=/path/to/mesen-agent \
  cargo test -p vtlxx --test nes_emulator nes_emulator_static_example \
  -- --ignored --exact --test-threads=1
```

The source header selects `nes-nrom` and the adjacent `static.chr`. The generated ROM is 40976 bytes: a 16-byte iNES header, 32 KiB PRG-ROM, and the exact 8 KiB CHR-ROM beside the source. Use a new output path because the CLI refuses to overwrite existing files.

The opt-in test builds the sample with Cargo's selected `vtlxx6502` executable, checks the ROM header and embedded CHR bytes, and runs that ROM for finite 90-frame and 150-frame observations. It checks background, frame, checker highlight, and checker gap pixels against one another and requires the two complete screenshots to match. This distinguishes a missing/incorrect tile or disabled rendering from successful output and catches any image change between observations. It verifies emulator output, not physical NES hardware.

## Recreate the CHR-ROM

The tiles are original and generated locally; no image download or external graphics source is used. Tile 0 is transparent to the universal backdrop, tile 1 fills the frame, and tile 2 alternates palette color 2 with transparent pixels. The other 509 tiles are zero-filled.

```sh
python3 crates/vtlxx/examples/nes/generate_static_chr.py
```

The script writes exactly 8192 bytes to `static.chr`. The test compares those bytes with the CHR section in the ROM it runs.

## Constraints

This sample targets NTSC NROM-256 with horizontal nametable mirroring and CHR-ROM. It is not a portable Rust or ordinary 6502 compile-run example. It demonstrates a fixed image only; animation, controller input, audio, sprites, alternate mirroring, PAL, other mappers, and real-hardware behavior are outside its scope.
