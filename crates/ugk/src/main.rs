// The real compiler and output publisher do not exist in this milestone.
fn main() -> std::process::ExitCode {
    if std::env::args_os().nth(1).as_deref() == Some(std::ffi::OsStr::new("compile")) {
        eprintln!("ugk6502: host error: compiler not implemented; no output written");
    } else {
        eprintln!("usage: ugk6502 compile SOURCE --format prg -o OUT [--max-cycles N]");
    }
    std::process::ExitCode::FAILURE
}
