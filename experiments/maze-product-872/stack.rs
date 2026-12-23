use std::{env, fs};
use vtlxx::Machine;

fn main() {
    let source = fs::read_to_string(env::args_os().nth(1).unwrap()).unwrap();
    let m = Machine::new().execute_source(&source).unwrap();
    let cells: Vec<_> = (0..25).map(|i| m.storage(i)).collect();
    println!("[{:?},{:?}]", cells, m.stack());
}
