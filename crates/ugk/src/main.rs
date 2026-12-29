fn main() -> std::process::ExitCode {
    match ugk::host::compile(std::env::args_os().skip(1), None) {
        Ok(()) => std::process::ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("ugk6502: {e}");
            std::process::ExitCode::FAILURE
        }
    }
}
