//! Fast archive- and emulator-independent regression for the standalone sample.
use std::fmt::Write;
use vtlxx::Machine;

const SOURCE: &str = include_str!("../examples/nes/maze-scroll/maze-scroll.vtl");

// Run the sample's actual declarations and tile procedure, not a Rust clone
// of its band/index arithmetic. Reference answers use the human-readable rows.
#[test]
fn scroll_terrain_uses_all_rows_and_rejects_out_of_world_points() {
    let (geometry, _) = SOURCE.split_once("&=move [").unwrap();
    let rows: Vec<_> = geometry
        .lines()
        .filter_map(|line| line.trim().strip_prefix('"')?.strip_suffix('"'))
        .collect();
    assert_eq!(rows.len(), 14);
    let mut program = geometry.to_owned();
    let mut expected = Vec::new();
    for (row, tiles) in rows.iter().enumerate() {
        assert_eq!(tiles.len(), 46);
        for (col, tile) in tiles.bytes().enumerate() {
            assert!(matches!(tile, b'0' | b'1'));
            writeln!(program, "W={} V={} tile=() $=T", 16 * col + 7, 16 * row + 9).unwrap();
            expected.push(tile - b'0');
        }
    }
    for (x, y) in [
        (736, 180),
        (751, 180),
        (767, 180),
        (-1, 16),
        (24, 224),
        (24, 256),
        (24, -1),
    ] {
        writeln!(program, "W={x} V={y} tile=() $=T").unwrap();
        expected.push(0);
    }
    let machine = Machine::new().execute_source(&program).unwrap();
    assert_eq!(machine.output(), expected);
    assert!(machine.stack().is_empty());
}
