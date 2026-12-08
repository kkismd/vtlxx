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

To run that generated ROM yourself with the pinned headless Mesen agent, first follow the [fixture README instructions](../../tests/fixtures/nes/README.md) to obtain and verify v0.1.0. Set `agent_dir` to that extracted release directory, then run:

```sh
mkdir "$out_dir/mesen-home"
"$agent_dir/mesen-agent" "$out_dir/static.nes" \
  --home "$out_dir/mesen-home" --frames 150 --timeout 58 --lua-timeout 2 \
  --lua crates/vtlxx/tests/fixtures/nes/static_check.lua \
  --screenshot "$out_dir/static.png" \
  >"$out_dir/mesen.jsonl" 2>"$out_dir/mesen.log"
```

This opens the ROM generated above, runs it for a finite 150 frames, and saves the observed screen to `$out_dir/static.png`; the JSONL and stderr logs are retained beside it. Open the PNG in an image viewer to inspect the captured display. Alternatively, open `$out_dir/static.nes` in any GUI emulator that supports NTSC NROM-256. These are manual ways to inspect the already-generated ROM. The ignored Cargo test below is a separate automated check that builds its own ROM and compares two captures.

The opt-in test builds the sample with Cargo's selected `vtlxx6502` executable, checks the ROM header and embedded CHR bytes, and runs that ROM for finite 90-frame and 150-frame observations. Its fixed v0.1.0 Mesen palette expectations are background `#666666`, frame `#64b0ff`, and checker highlight `#fffeff`. It checks the frame at `(82,90)`, its right and bottom edges at `(172,90)` and `(90,148)`, the adjacent background at `(176,90)` and `(90,152)`, and both checker pixel values at `(88,96)` and `(89,96)`. Thus shortening either edge, shifting or filling the figure, disabling rendering, or swapping its color roles fails an assertion. It also requires both complete screenshots to match, verifying that the image persists for 60 frames. This checks emulator output, not physical NES hardware.

## Recreate the CHR-ROM

The tiles are original and generated locally; no image download or external graphics source is used. Tile 0 is transparent to the universal backdrop, tile 1 fills the frame, and tile 2 alternates palette color 2 with transparent pixels. The other 509 tiles are zero-filled.

```sh
python3 crates/vtlxx/examples/nes/generate_static_chr.py
```

The script writes exactly 8192 bytes to `static.chr`. The test compares those bytes with the CHR section in the ROM it runs.

## Constraints

This sample targets NTSC NROM-256 with horizontal nametable mirroring and CHR-ROM. It is not a portable Rust or ordinary 6502 compile-run example. It demonstrates a fixed image only; animation, controller input, audio, sprites, alternate mirroring, PAL, other mappers, and real-hardware behavior are outside its scope.
