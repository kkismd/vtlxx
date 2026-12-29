// Assemble the production guest and its embedded NES templates together. Rust never
// constructs opcodes or fixes up the output PRG. Test fixtures are separate links.
use std::{env, path::PathBuf, process::Command};

fn main() {
    println!("cargo:rerun-if-changed=asm");
    let out = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    let asm = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").unwrap()).join("asm");
    for (tool, args) in [
        (
            "ca65",
            vec![
                asm.join("compiler.s"),
                "-I".into(),
                asm.clone(),
                "-o".into(),
                "compiler.o".into(),
            ],
        ),
        (
            "ld65",
            vec![
                "-C".into(),
                asm.join("product.cfg"),
                "compiler.o".into(),
                "-o".into(),
                "compiler.bin".into(),
                "-Ln".into(),
                "compiler.lbl".into(),
                "-m".into(),
                "compiler.map".into(),
            ],
        ),
    ] {
        let ok = Command::new(tool)
            .args(args)
            .current_dir(&out)
            .status()
            .unwrap_or_else(|e| panic!("{tool} required to build UGK!: {e}"));
        assert!(
            ok.success(),
            "{tool} failed building the production compiler"
        );
    }
}
