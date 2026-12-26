use std::ffi::{OsStr, OsString};
use std::fs;
use std::io::{self, Write};
#[cfg(target_os = "linux")]
use std::os::fd::FromRawFd;
use std::path::{Path, PathBuf};
use std::process::{Command, Output, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

#[path = "vtlxx6502_nes/config.rs"]
mod nes_config;
#[path = "vtlxx6502_nes/io.rs"]
mod nes_io;
mod vtlxx6502_host;
#[cfg(target_os = "linux")]
mod vtlxx6502_tty;

const DEFAULT_CYCLE_LIMIT: u32 = 4_000_000;
const MAX_SOURCE_LEN: usize = u16::MAX as usize;
static NEXT_TEMP_ID: AtomicU64 = AtomicU64::new(0);

const USAGE: &str = "Usage: vtlxx6502 <source.vtl> [--runtime-input <path> | --interactive] [--cycle-limit <cycles>] [--seed <signed16>] [--raw-tty]\n\
       vtlxx6502 <source.vtl> --target nes-nrom --chr <path> [NES options]\n\
Compile and run on Linux or Windows, or build an NES NROM-256 ROM without running it.\n\
Interactive and raw terminal modes are supported only on Linux.\n\
NES settings may also be supplied in source-leading ;@ comments. CLI settings override them.\n\
Source-comment CHR paths are relative to the source directory; CLI paths and -o are relative to cwd.\n\
Options:\n\
  --raw-tty               Enable raw terminal input (interactive only)\n\
  --runtime-input <path>  Supply raw runtime input bytes\n\
  --interactive           Read runtime input from stdin; default to unlimited cycles\n\
  --cycle-limit <cycles>  For normal execution: batch default 4000000, interactive default unlimited\n\
  --seed <signed16>       Set the initial PRNG seed (default: OS entropy)\n\
  --target nes-nrom       Select NES build (runtime input, interactive, raw tty, seed unsupported)\n\
  --prg 32                PRG size in KiB (default: 32)\n\
  --chr <path>            Required 8192-byte raw CHR file\n\
  --mirroring <mode>      horizontal (default) or vertical\n\
  --nmi <name>            Register a fixed 8-bit Write (default: none)\n\
  -o <path>               Output path (default: source with .nes extension; no overwrite)\n\
  --cycle-limit <cycles>  For NES builds, bound guest compile cycles (default: unlimited; interrupt a stuck build)\n\
  -h, --help              Show this help\n";

struct TempDir(PathBuf);

impl TempDir {
    fn new() -> Result<Self, String> {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map_err(|error| format!("temporary directory clock: {error}"))?
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "vtlxx-vtlxx6502-{}-{nonce}-{}",
            std::process::id(),
            NEXT_TEMP_ID.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).map_err(|error| {
            format!(
                "create temporary build directory {}: {error}",
                path.display()
            )
        })?;
        Ok(Self(path))
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[derive(Debug)]
struct Arguments {
    source: PathBuf,
    runtime_input: Option<PathBuf>,
    cycle_limit: Option<u32>,
    seed: Option<i16>,
    interactive: bool,
    raw_tty: bool,
    nes: nes_config::Unresolved,
}

#[derive(Debug)]
enum ParsedArguments {
    Help,
    Run(Arguments),
}

fn check_host_support(os: &str, interactive: bool, raw_tty: bool) -> Result<(), String> {
    match os {
        "linux" => Ok(()),
        "windows" if !interactive && !raw_tty => Ok(()),
        "windows" => Err("interactive and raw tty execution is supported only on Linux".into()),
        _ => Err("mos6502 execution is supported only on Linux and Windows".into()),
    }
}

fn parse_arguments(args: impl IntoIterator<Item = OsString>) -> Result<ParsedArguments, String> {
    let mut args = args.into_iter();
    let mut source = None;
    let mut runtime_input = None;
    let mut cycle_limit = None;
    let mut interactive = false;
    let mut seed = None;
    let mut seed_seen = false;
    let mut raw_tty = false;
    let mut nes = nes_config::Unresolved::default();
    while let Some(arg) = args.next() {
        if arg == "-h" || arg == "--help" {
            return Ok(ParsedArguments::Help);
        }
        if arg == "--raw-tty" {
            if raw_tty {
                return Err("--raw-tty may be specified only once".into());
            }
            raw_tty = true;
        } else if arg == "--interactive" {
            if interactive {
                return Err("--interactive may be specified only once".into());
            }
            interactive = true;
        } else if arg == "--runtime-input" {
            if runtime_input.is_some() {
                return Err("--runtime-input may be specified only once".into());
            }
            runtime_input =
                Some(PathBuf::from(args.next().ok_or_else(|| {
                    "--runtime-input requires a path".to_string()
                })?));
        } else if arg == "--cycle-limit" {
            if cycle_limit.is_some() {
                return Err("--cycle-limit may be specified only once".into());
            }
            let value = args
                .next()
                .ok_or_else(|| "--cycle-limit requires a positive decimal integer".to_string())?;
            let value = value
                .to_str()
                .ok_or_else(|| "--cycle-limit requires a positive decimal integer".to_string())?;
            if value.is_empty() || !value.bytes().all(|byte| byte.is_ascii_digit()) {
                return Err("--cycle-limit requires a positive decimal integer".into());
            }
            let parsed_limit = value
                .parse::<u32>()
                .map_err(|_| "--cycle-limit is outside the supported range".to_string())?;
            if parsed_limit == 0 {
                return Err("--cycle-limit must be greater than zero".into());
            }
            cycle_limit = Some(parsed_limit);
        } else if arg == "--seed" {
            if seed_seen {
                return Err("--seed may be specified only once".into());
            }
            seed_seen = true;
            let value = args
                .next()
                .ok_or_else(|| "--seed requires a signed 16-bit decimal integer".to_string())?;
            let value = value
                .to_str()
                .ok_or_else(|| "--seed requires a signed 16-bit decimal integer".to_string())?;
            let digits = value
                .strip_prefix('-')
                .or_else(|| value.strip_prefix('+'))
                .unwrap_or(value);
            if digits.is_empty() || !digits.bytes().all(|byte| byte.is_ascii_digit()) {
                return Err("--seed requires a signed 16-bit decimal integer".into());
            }
            seed = Some(
                value
                    .parse::<i16>()
                    .map_err(|_| "--seed is outside the signed 16-bit range".to_string())?,
            );
        } else if let Some(key) = [
            ("--target", "target"),
            ("--prg", "prg"),
            ("--chr", "chr"),
            ("--mirroring", "mirroring"),
            ("--nmi", "nmi"),
            ("-o", "output"),
        ]
        .iter()
        .find_map(|(option, key)| (arg == *option).then_some(*key))
        {
            let value = args
                .next()
                .ok_or_else(|| format!("{} requires a value", arg.to_string_lossy()))?;
            if value.to_string_lossy().starts_with('-') {
                return Err(format!("{} requires a value", arg.to_string_lossy()));
            }
            nes.set(key, &value)?;
        } else if arg.to_string_lossy().starts_with('-') {
            return Err(format!("unknown option: {}", arg.to_string_lossy()));
        } else if source.replace(PathBuf::from(arg)).is_some() {
            return Err("exactly one source file is supported".into());
        }
    }
    if interactive && runtime_input.is_some() {
        return Err("--interactive and --runtime-input are mutually exclusive".into());
    }
    if raw_tty && !interactive {
        return Err("--raw-tty requires --interactive".into());
    }
    if nes.has_target() && (interactive || raw_tty || runtime_input.is_some() || seed.is_some()) {
        return Err(
            "NES target does not support runtime input, interactive mode, raw tty, or seed".into(),
        );
    }
    check_host_support(std::env::consts::OS, interactive, raw_tty)?;
    #[cfg(target_os = "linux")]
    if raw_tty && unsafe { libc::isatty(libc::STDIN_FILENO) } != 1 {
        return Err("--raw-tty requires a TTY on stdin".into());
    }
    let source = source.ok_or_else(|| "a source file path is required".to_string())?;
    Ok(ParsedArguments::Run(Arguments {
        source,
        runtime_input,
        cycle_limit,
        seed,
        interactive,
        raw_tty,
        nes,
    }))
}

fn frame_input(source: &[u8], runtime_input: &[u8]) -> Result<Vec<u8>, String> {
    let length = u16::try_from(source.len()).map_err(|_| {
        format!(
            "source is {} bytes; maximum supported length is {MAX_SOURCE_LEN} bytes",
            source.len()
        )
    })?;
    let mut framed = Vec::with_capacity(2 + source.len() + runtime_input.len());
    framed.extend_from_slice(&length.to_le_bytes());
    framed.extend_from_slice(source);
    framed.extend_from_slice(runtime_input);
    Ok(framed)
}

fn run_tool(tool: &str, stage: &str, args: &[&OsStr], input: &[u8]) -> Result<Output, String> {
    let mut child = Command::new(tool)
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("{stage}: could not start {tool}: {error}"))?;
    if !input.is_empty() {
        child
            .stdin
            .take()
            .expect("piped stdin")
            .write_all(input)
            .map_err(|error| format!("{stage}: could not write stdin to {tool}: {error}"))?;
    }
    child
        .wait_with_output()
        .map_err(|error| format!("{stage}: could not collect {tool} output: {error}"))
}

fn require_success(stage: &str, tool: &str, output: &Output) -> Result<(), String> {
    if output.status.success() {
        return Ok(());
    }
    Err(format!(
        "{stage}: {tool} exited with {}\n{}",
        output.status,
        String::from_utf8_lossy(&output.stderr)
    ))
}

fn raw_link_args(config: &Path, output: &Path, objects: &[PathBuf]) -> Vec<OsString> {
    use vtlxx6502_host::image::{LOAD, SERVICE_START};
    let mut args = vec![
        OsString::from("-C"),
        config.into(),
        OsString::from("-D"),
        format!("VTLXX_LOAD=0x{LOAD:04x}").into(),
        OsString::from("-D"),
        format!("VTLXX_SERVICE=0x{SERVICE_START:04x}").into(),
        OsString::from("-o"),
        output.into(),
    ];
    args.extend(objects.iter().map(|path| path.as_os_str().to_owned()));
    args
}

fn build_image(entropy_seed: Option<u16>) -> Result<(TempDir, PathBuf), String> {
    let crate_root = Path::new(env!("CARGO_MANIFEST_DIR"));
    let sources = [
        "6502/target/sim65_cli.s",
        "6502/frontend/basic.s",
        "6502/frontend/source.s",
        "6502/compiler/session.s",
        "6502/compiler/arena.s",
        "6502/compiler/emitter.s",
        "6502/compiler/owner.s",
        "6502/compiler/binding.s",
        "6502/target/zp_layout.s",
        "6502/runtime/state.s",
        "6502/runtime/primitives.s",
        "6502/runtime/arithmetic.s",
        "6502/target/mos6502_adapter.s",
    ];
    let temp = TempDir::new()?;
    let mut objects = Vec::with_capacity(sources.len());
    for (index, source) in sources.iter().enumerate() {
        let source = crate_root.join(source);
        let object = temp.0.join(format!("{index}.o"));
        let mut assemble_args = vec![OsStr::new("-D"), OsStr::new("VTLXX_RAW")];
        let entropy_define =
            entropy_seed.map(|seed| OsString::from(format!("SIM65_ENTROPY_SEED=${seed:04X}")));
        if source.ends_with("6502/target/mos6502_adapter.s")
            && let Some(define) = &entropy_define
        {
            assemble_args.extend([OsStr::new("-D"), define.as_os_str()]);
        }
        assemble_args.extend([source.as_os_str(), OsStr::new("-o"), object.as_os_str()]);
        let output = run_tool("ca65", "assemble", &assemble_args, &[])?;
        require_success("assemble", "ca65", &output)?;
        objects.push(object);
    }

    let executable = temp.0.join("vtlxx6502.prg");
    let link_args = raw_link_args(
        &crate_root.join("6502/target/mos6502.cfg"),
        &executable,
        &objects,
    );
    let link_args: Vec<_> = link_args.iter().map(OsString::as_os_str).collect();
    let output = run_tool("ld65", "link", &link_args, &[])?;
    require_success("link", "ld65", &output)?;
    Ok((temp, executable))
}

fn build_and_run(
    input: &[u8],
    cycle_limit: Option<u32>,
    interactive: bool,
    entropy_seed: Option<u16>,
    raw_tty: bool,
) -> Result<RunResult, String> {
    check_host_support(std::env::consts::OS, interactive, raw_tty)?;
    let (_temp, executable) = build_image(entropy_seed)?;
    execute_mos(&executable, input, cycle_limit, interactive, raw_tty)
}

// `?` on the large runner result creates extra stack temporaries in debug builds.
#[allow(clippy::question_mark)]
fn execute_mos(
    executable: &Path,
    input: &[u8],
    cycle_limit: Option<u32>,
    interactive: bool,
    raw_tty: bool,
) -> Result<RunResult, String> {
    use vtlxx6502_host::HostRunner;
    let image = fs::read(executable).map_err(|error| format!("read image: {error}"))?;
    let limit = cycle_limit.map(u64::from);
    let result = if interactive {
        interactive_runner(&image, input, limit)
    } else {
        HostRunner::new(&image, input.to_vec(), limit)
            .map_err(|error| format!("mos6502 host: {error}"))
    };
    let mut runner = match result {
        Ok(runner) => runner,
        Err(error) => return Err(error),
    };
    let outcome = {
        let mut out = io::stdout().lock();
        if raw_tty {
            run_raw_tty(&mut runner, &mut out)?
        } else {
            runner
                .run_to(&mut out)
                .map_err(|error| format!("mos6502 host: {error}"))?
        }
    };
    Ok(RunResult::from(outcome))
}

#[cfg(target_os = "linux")]
fn interactive_runner(
    image: &[u8],
    input: &[u8],
    limit: Option<u64>,
) -> Result<vtlxx6502_host::HostRunner, String> {
    let fd = unsafe { libc::dup(libc::STDIN_FILENO) };
    if fd < 0 {
        return Err(format!("duplicate stdin: {}", io::Error::last_os_error()));
    }
    let fd = unsafe { std::os::fd::OwnedFd::from_raw_fd(fd) };
    vtlxx6502_host::HostRunner::interactive(image, input.to_vec(), fd, limit)
        .map_err(|error| format!("mos6502 host: {error}"))
}

#[cfg(not(target_os = "linux"))]
fn interactive_runner(
    _: &[u8],
    _: &[u8],
    _: Option<u64>,
) -> Result<vtlxx6502_host::HostRunner, String> {
    Err("interactive execution is supported only on Linux".into())
}

#[cfg(target_os = "linux")]
fn run_raw_tty(
    runner: &mut vtlxx6502_host::HostRunner,
    out: &mut dyn Write,
) -> Result<vtlxx6502_host::HostOutcome, String> {
    let mut tty = vtlxx6502_tty::RawTty::new(libc::STDIN_FILENO)
        .map_err(|error| format!("raw tty: {error}"))?;
    let signal_fd = tty.signal_fd();
    let result = runner.run_to_with_signals(out, signal_fd, &mut |woken| {
        if woken || tty.pending() {
            tty.process_signals()
        } else {
            Ok(None)
        }
    });
    tty.restore()
        .map_err(|error| format!("restore tty: {error}"))?;
    result.map_err(|error| format!("mos6502 host: {error}"))
}

#[cfg(not(target_os = "linux"))]
fn run_raw_tty(
    _: &mut vtlxx6502_host::HostRunner,
    _: &mut dyn Write,
) -> Result<vtlxx6502_host::HostOutcome, String> {
    Err("raw tty is supported only on Linux".into())
}

#[derive(Debug, PartialEq, Eq)]
struct RunResult {
    status: i32,
    detail: String,
}

impl From<vtlxx6502_host::HostOutcome> for RunResult {
    fn from(outcome: vtlxx6502_host::HostOutcome) -> Self {
        use vtlxx6502_host::HostOutcome;
        let mut detail = String::new();
        let status = match outcome {
            HostOutcome::GuestExit { status, .. } => i32::from(status),
            HostOutcome::CycleLimit { .. } => {
                detail.push_str("mos6502 cycle limit exceeded");
                126
            }
            HostOutcome::Interrupted { signal } => {
                detail = format!("interrupted by signal {signal}");
                128 + signal
            }
        };
        Self { status, detail }
    }
}

impl RunResult {
    fn diagnostic(&self) -> Option<String> {
        if self.status == 0 {
            return None;
        }
        let status = self.status;
        if self.detail.is_empty() && (129..=132).contains(&status) {
            let cause = match status & 0x7f {
                1 => "source or transport error",
                2 => "syntax error",
                3 => "literal range error",
                4 => "compiler resource error",
                _ => unreachable!(),
            };
            Some(format!(
                "6502 compilation failed (frontend status {}): {cause}",
                status & 0x7f
            ))
        } else if self.detail.is_empty() {
            Some(format!("mos6502 guest exited with status {status}"))
        } else {
            Some(format!(
                "mos6502 guest exited with status {status}: {}",
                self.detail.trim()
            ))
        }
    }
}

fn os_entropy16() -> io::Result<u16> {
    let mut bytes = [0; 2];
    getrandom::fill(&mut bytes).map_err(|error| io::Error::other(error.to_string()))?;
    Ok(u16::from_le_bytes(bytes))
}

#[derive(Debug)]
enum Execution {
    Run(RunResult),
    NesBuilt(PathBuf),
}

fn execute(arguments: Arguments) -> Result<Execution, String> {
    execute_with_provider(arguments, os_entropy16)
}

fn select_entropy_seed(
    seed: Option<i16>,
    provider: impl FnOnce() -> io::Result<u16>,
) -> Option<u16> {
    seed.map(|seed| seed as u16).or_else(|| provider().ok())
}

// Only normal execution inherits the batch watchdog; NES compilation is separate.
fn run_cycle_limit(explicit: Option<u32>, interactive: bool) -> Option<u32> {
    explicit.or((!interactive).then_some(DEFAULT_CYCLE_LIMIT))
}

fn execute_with_provider(
    arguments: Arguments,
    provider: impl FnOnce() -> io::Result<u16>,
) -> Result<Execution, String> {
    let source = fs::read(&arguments.source)
        .map_err(|error| format!("read source {}: {error}", arguments.source.display()))?;
    let source_settings = nes_config::parse_source(&source)?;
    let config = nes_config::resolve(
        arguments.nes,
        source_settings,
        &arguments.source,
        arguments.cycle_limit,
    )?;
    if let Some(config) = config {
        if arguments.interactive
            || arguments.raw_tty
            || arguments.runtime_input.is_some()
            || arguments.seed.is_some()
        {
            return Err(
                "NES target does not support runtime input, interactive mode, raw tty, or seed"
                    .into(),
            );
        }
        if source.len() > MAX_SOURCE_LEN {
            return Err(format!(
                "source is {} bytes; maximum supported length is {MAX_SOURCE_LEN} bytes",
                source.len()
            ));
        }
        let chr = nes_io::read_chr(&config.chr)?;
        nes_io::check_output(&config.output)?;
        let rom = vtlxx6502_host::build_rom(
            &source,
            &chr,
            config.mirroring,
            config.nmi.as_deref().map(str::as_bytes),
            config.compile_limit.map(u64::from),
        )?;
        if let Some(warning) = nes_io::publish(&config.output, &rom)? {
            eprintln!("vtlxx6502: warning: {warning}");
        }
        return Ok(Execution::NesBuilt(config.output));
    }
    // Explicit seeds bypass the host entropy provider; unavailable entropy is allowed.
    let entropy_seed = select_entropy_seed(arguments.seed, provider);
    let runtime_input = match arguments.runtime_input {
        Some(path) => fs::read(&path)
            .map_err(|error| format!("read runtime input {}: {error}", path.display()))?,
        None => Vec::new(),
    };
    let input = frame_input(&source, &runtime_input)?;
    build_and_run(
        &input,
        run_cycle_limit(arguments.cycle_limit, arguments.interactive),
        arguments.interactive,
        entropy_seed,
        arguments.raw_tty,
    )
    .map(Execution::Run)
}

fn main() {
    let parsed = match parse_arguments(std::env::args_os().skip(1)) {
        Ok(parsed) => parsed,
        Err(error) => {
            eprintln!("vtlxx6502: {error}\n{USAGE}");
            std::process::exit(2);
        }
    };
    match parsed {
        ParsedArguments::Help => print!("{USAGE}"),
        ParsedArguments::Run(arguments) => match execute(arguments) {
            Ok(Execution::NesBuilt(path)) => println!("{}", path.display()),
            Ok(Execution::Run(output)) => {
                if let Some(message) = output.diagnostic() {
                    eprintln!("vtlxx6502: {message}");
                    std::process::exit(output.status);
                }
                if !output.detail.is_empty() {
                    let _ = io::stderr().write_all(output.detail.as_bytes());
                }
            }
            Err(error) => {
                eprintln!("vtlxx6502: {error}");
                std::process::exit(2);
            }
        },
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn host_outcomes_preserve_status_and_diagnostics() {
        use vtlxx6502_host::HostOutcome;
        let cases = [
            (
                HostOutcome::GuestExit {
                    status: 0,
                    cycles: 1,
                },
                0,
                None,
            ),
            (
                HostOutcome::GuestExit {
                    status: 5,
                    cycles: 1,
                },
                5,
                Some("mos6502 guest exited with status 5"),
            ),
            (
                HostOutcome::GuestExit {
                    status: 129,
                    cycles: 1,
                },
                129,
                Some("6502 compilation failed (frontend status 1): source or transport error"),
            ),
            (
                HostOutcome::GuestExit {
                    status: 130,
                    cycles: 1,
                },
                130,
                Some("6502 compilation failed (frontend status 2): syntax error"),
            ),
            (
                HostOutcome::GuestExit {
                    status: 131,
                    cycles: 1,
                },
                131,
                Some("6502 compilation failed (frontend status 3): literal range error"),
            ),
            (
                HostOutcome::GuestExit {
                    status: 132,
                    cycles: 1,
                },
                132,
                Some("6502 compilation failed (frontend status 4): compiler resource error"),
            ),
            (
                HostOutcome::CycleLimit { cycles: 1 },
                126,
                Some("mos6502 guest exited with status 126: mos6502 cycle limit exceeded"),
            ),
            (
                HostOutcome::Interrupted { signal: 2 },
                130,
                Some("mos6502 guest exited with status 130: interrupted by signal 2"),
            ),
        ];
        for (outcome, status, diagnostic) in cases {
            let result = RunResult::from(outcome);
            assert_eq!(result.status, status);
            assert_eq!(result.diagnostic().as_deref(), diagnostic);
        }
    }

    #[test]
    #[ignore = "requires ca65 and ld65; run with --ignored"]
    fn byte_access_test_address_is_free_in_product_link() {
        let (temp, _) = build_image(Some(1234)).unwrap();
        let mut objects: Vec<_> = std::fs::read_dir(&temp.0)
            .unwrap()
            .map(|entry| entry.unwrap().path())
            .filter_map(|path| {
                let index = path.file_stem()?.to_str()?.parse::<usize>().ok()?;
                (path.extension()? == "o").then_some((index, path))
            })
            .collect();
        objects.sort_by_key(|(index, _)| *index);
        assert!(!objects.is_empty());
        let objects: Vec<_> = objects.into_iter().map(|(_, path)| path).collect();
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        let map = temp.0.join("test.map");
        let mut args = raw_link_args(
            &root.join("6502/target/mos6502.cfg"),
            &temp.0.join("test.bin"),
            &objects,
        );
        args.extend([OsString::from("-m"), map.as_os_str().to_owned()]);
        let args: Vec<_> = args.iter().map(OsString::as_os_str).collect();
        let output = run_tool("ld65", "link", &args, &[]).unwrap();
        require_success("link", "ld65", &output).unwrap();
        let map = std::fs::read_to_string(map).unwrap();
        let segments = map.split("Segment list:").nth(1).unwrap();
        let segments = segments.split("Exports list").next().unwrap();
        let mut seen = false;
        for line in segments.lines() {
            let columns: Vec<_> = line.split_whitespace().collect();
            if columns.len() < 4 {
                continue;
            }
            if let (Ok(start), Ok(end)) = (
                u32::from_str_radix(columns[1], 16),
                u32::from_str_radix(columns[2], 16),
            ) {
                seen = true;
                assert!(end < 0xf000 || start > 0xf1ff, "occupied test RAM: {line}");
            }
        }
        assert!(seen);
    }

    #[test]
    fn framing_preserves_source_and_binary_runtime_input() {
        assert_eq!(
            frame_input(b"A=1\n", &[0, 0xff]).unwrap(),
            [4, 0, b'A', b'=', b'1', b'\n', 0, 0xff]
        );
    }

    #[test]
    fn framing_accepts_u16_max_and_rejects_longer_source() {
        let max_source = vec![b' '; MAX_SOURCE_LEN];
        assert_eq!(
            frame_input(&max_source, &[]).unwrap().len(),
            MAX_SOURCE_LEN + 2
        );
        let oversized_source = vec![b' '; MAX_SOURCE_LEN + 1];
        assert!(frame_input(&oversized_source, &[]).is_err());
    }

    #[test]
    #[cfg(any(target_os = "linux", target_os = "windows"))]
    fn argument_errors_are_classified() {
        let parse = |args: Vec<OsString>| parse_arguments(args);
        assert!(
            parse(Vec::<OsString>::new())
                .unwrap_err()
                .contains("source file")
        );
        assert!(
            parse(vec!["source.vtl".into(), "--wat".into()])
                .unwrap_err()
                .contains("unknown option")
        );
        assert!(
            parse(vec!["one.vtl".into(), "two.vtl".into()])
                .unwrap_err()
                .contains("exactly one")
        );
        assert!(
            parse(vec!["source.vtl".into(), "--runtime-input".into()])
                .unwrap_err()
                .contains("requires a path")
        );
        for value in ["", "+", "1x", "32768", "-32769"] {
            assert!(
                parse(vec!["source.vtl".into(), "--seed".into(), value.into()]).is_err(),
                "accepted invalid seed {value:?}"
            );
        }
        for seed in ["0", "1", "+1", "-1", "-32768", "32767"] {
            assert!(matches!(
                parse(vec!["source.vtl".into(), "--seed".into(), seed.into()]),
                Ok(ParsedArguments::Run(Arguments { seed: Some(_), .. }))
            ));
        }
        assert!(parse(vec!["source.vtl".into(), "--seed".into()]).is_err());
        assert!(
            parse(vec![
                "source.vtl".into(),
                "--seed".into(),
                "1".into(),
                "--seed".into(),
                "2".into()
            ])
            .is_err()
        );
        #[cfg(target_os = "linux")]
        match parse(vec![
            "source.vtl".into(),
            "--seed".into(),
            "-32768".into(),
            "--interactive".into(),
            "--cycle-limit".into(),
            "12".into(),
        ])
        .unwrap()
        {
            ParsedArguments::Run(arguments) => {
                assert_eq!(arguments.seed, Some(i16::MIN));
                assert!(arguments.interactive);
                assert_eq!(arguments.cycle_limit, Some(12));
            }
            ParsedArguments::Help => panic!("expected run arguments"),
        }
        for value in ["0", "-1", "", "12x", "4294967296"] {
            assert!(
                parse(vec![
                    "source.vtl".into(),
                    "--cycle-limit".into(),
                    value.into()
                ])
                .is_err(),
                "accepted invalid cycle limit {value:?}"
            );
        }
        assert!(
            parse(vec!["source.vtl".into(), "--cycle-limit".into()])
                .unwrap_err()
                .contains("requires")
        );
        assert!(
            parse(vec![
                "source.vtl".into(),
                "--cycle-limit".into(),
                "100".into(),
                "--cycle-limit".into(),
                "200".into(),
            ])
            .unwrap_err()
            .contains("only once")
        );
        match parse(vec![
            "source.vtl".into(),
            "--cycle-limit".into(),
            "256000000".into(),
            "--runtime-input".into(),
            "input.bin".into(),
        ])
        .unwrap()
        {
            ParsedArguments::Run(arguments) => {
                assert_eq!(arguments.cycle_limit, Some(256_000_000));
                assert_eq!(arguments.runtime_input, Some(PathBuf::from("input.bin")));
            }
            ParsedArguments::Help => panic!("expected run arguments"),
        }
        match parse(vec!["source.vtl".into()]).unwrap() {
            ParsedArguments::Run(arguments) => {
                assert_eq!(arguments.cycle_limit, None);
            }
            ParsedArguments::Help => panic!("expected run arguments"),
        }
        #[cfg(target_os = "linux")]
        match parse(vec!["source.vtl".into(), "--interactive".into()]).unwrap() {
            ParsedArguments::Run(arguments) => {
                assert!(arguments.interactive);
                assert_eq!(arguments.cycle_limit, None);
            }
            ParsedArguments::Help => panic!("expected run arguments"),
        }
        assert!(
            parse(vec![
                "source.vtl".into(),
                "--interactive".into(),
                "--runtime-input".into(),
                "input".into()
            ])
            .is_err()
        );
        assert!(
            parse(vec![
                "source.vtl".into(),
                "--interactive".into(),
                "--interactive".into()
            ])
            .is_err()
        );
    }

    #[test]
    fn old_engine_flag_is_rejected() {
        for args in [
            vec!["missing.vtl", "--engine"],
            vec!["missing.vtl", "--engine", "sim65"],
            vec!["missing.vtl", "--engine", "mos6502"],
        ] {
            assert!(
                parse_arguments(args.into_iter().map(OsString::from))
                    .unwrap_err()
                    .contains("unknown option")
            );
        }
    }

    #[test]
    #[cfg(not(any(target_os = "linux", target_os = "windows")))]
    fn execution_is_rejected_before_source_access() {
        let error = parse_arguments(["missing.vtl"].map(OsString::from)).unwrap_err();
        assert!(error.contains("supported only on Linux"));
        assert!(matches!(
            parse_arguments(["--help"].map(OsString::from)),
            Ok(ParsedArguments::Help)
        ));
    }

    #[test]
    fn host_support_rejects_unadopted_systems_and_windows_interactive() {
        assert!(check_host_support("linux", true, true).is_ok());
        assert!(check_host_support("windows", false, false).is_ok());
        assert!(check_host_support("windows", true, false).is_err());
        assert!(check_host_support("windows", false, true).is_err());
        assert!(check_host_support("macos", false, false).is_err());
    }

    #[test]
    fn normal_execution_resolves_omitted_limits_by_input_mode() {
        assert_eq!(run_cycle_limit(None, false), Some(4_000_000));
        assert_eq!(run_cycle_limit(None, true), None);
        for interactive in [false, true] {
            assert_eq!(run_cycle_limit(Some(123), interactive), Some(123));
        }
    }

    #[test]
    fn explicit_seed_bypasses_entropy_provider() {
        let mut called = false;
        assert_eq!(
            select_entropy_seed(Some(-1), || {
                called = true;
                Err(io::Error::other("must not be called"))
            }),
            Some(u16::MAX)
        );
        assert!(!called);
        assert_eq!(select_entropy_seed(None, || Ok(0x80ff)), Some(0x80ff));
        assert_eq!(
            select_entropy_seed(None, || Err(io::Error::other("no entropy"))),
            None
        );
    }

    #[test]
    #[cfg(any(target_os = "linux", target_os = "windows"))]
    fn nes_cli_arguments_resolve_all_fields_and_override_source() {
        let args = [
            "games/demo.vtl",
            "--target",
            "nes-nrom",
            "--prg",
            "32",
            "--chr",
            "cli tiles.chr",
            "--mirroring",
            "vertical",
            "--nmi",
            "tick",
            "-o",
            "build/game.nes",
            "--cycle-limit",
            "9876543",
        ];
        let ParsedArguments::Run(args) = parse_arguments(args.map(OsString::from)).unwrap() else {
            panic!("expected run arguments");
        };
        let source =
            b";@target nes-nrom\n;@chr source.chr\n;@mirroring horizontal\n;@nmi vblank\nA=1\n";
        let settings = nes_config::parse_source(source).unwrap();
        assert_eq!(
            nes_config::resolve(args.nes, settings, &args.source, args.cycle_limit).unwrap(),
            Some(nes_config::NesConfig {
                target: (),
                prg: 32,
                chr: "cli tiles.chr".into(),
                mirroring: nes_config::Mirroring::Vertical,
                nmi: Some("tick".into()),
                output: "build/game.nes".into(),
                compile_limit: Some(9_876_543),
            })
        );
    }

    #[test]
    #[cfg(any(target_os = "linux", target_os = "windows"))]
    fn source_nes_target_rejects_runtime_options_before_execution() {
        let temp = TempDir::new().unwrap();
        let path = temp.0.join("input.vtl");
        fs::write(&path, b";@target nes-nrom\n;@chr tiles\n?=123\n").unwrap();
        for options in [
            vec!["--seed", "1"],
            vec!["--runtime-input", "missing-input"],
        ] {
            let args = std::iter::once(path.clone().into_os_string())
                .chain(options.into_iter().map(OsString::from));
            let ParsedArguments::Run(args) = parse_arguments(args).unwrap() else {
                panic!("expected run arguments");
            };
            let error = execute_with_provider(args, || panic!("entropy must not be requested"))
                .unwrap_err();
            assert!(
                error.contains("NES target does not support runtime input"),
                "{error}"
            );
            assert!(!path.with_extension("nes").exists());
        }
        #[cfg(target_os = "linux")]
        {
            let args = [path.clone().into_os_string(), "--interactive".into()];
            let ParsedArguments::Run(args) = parse_arguments(args).unwrap() else {
                panic!()
            };
            let error = execute_with_provider(args, || panic!("entropy must not be requested"))
                .unwrap_err();
            assert!(
                error.contains("NES target does not support runtime input"),
                "{error}"
            );
            assert!(!path.with_extension("nes").exists());
        }
        let error = parse_arguments(
            [
                "missing",
                "--target",
                "nes-nrom",
                "--interactive",
                "--raw-tty",
            ]
            .map(OsString::from),
        )
        .unwrap_err();
        assert!(
            error.contains("NES target does not support runtime input"),
            "{error}"
        );
    }

    #[test]
    #[cfg(any(target_os = "linux", target_os = "windows"))]
    #[ignore = "requires ca65 and ld65"]
    fn nes_dispatch_succeeds_without_entropy_or_runtime() {
        let temp = TempDir::new().unwrap();
        fs::write(temp.0.join("tiles"), vec![0; 8192]).unwrap();
        let chr = temp.0.join("tiles").to_str().unwrap().to_owned();
        for (source, options) in [
            (
                b"?=123".as_slice(),
                vec!["--target", "nes-nrom", "--chr", chr.as_str()],
            ),
            (b";@target nes-nrom\n;@chr tiles\n?=123".as_slice(), vec![]),
        ] {
            let path = temp.0.join("input.vtl");
            fs::write(&path, source).unwrap();
            let args = std::iter::once(path.clone().into_os_string()).chain(
                options
                    .into_iter()
                    .chain(["--cycle-limit", "4000000"])
                    .map(OsString::from),
            );
            let ParsedArguments::Run(args) = parse_arguments(args).unwrap() else {
                panic!()
            };
            let result = execute_with_provider(args, || panic!("entropy must not be requested"));
            assert!(matches!(result.unwrap(), Execution::NesBuilt(_)));
            assert_eq!(
                fs::metadata(path.with_extension("nes")).unwrap().len(),
                40976
            );
            fs::remove_file(path.with_extension("nes")).unwrap();
            assert_eq!(fs::read(path).unwrap(), source);
        }
    }

    #[test]
    #[cfg(any(target_os = "linux", target_os = "windows"))]
    fn nes_arguments_reject_invalid_options() {
        for args in [
            vec!["missing", "--target", "nes-nrom", "--seed", "1"],
            vec!["missing", "--target", "nes-nrom", "--interactive"],
            vec![
                "missing",
                "--target",
                "nes-nrom",
                "--runtime-input",
                "input",
            ],
            vec!["missing", "--target", "bad"],
            vec!["missing", "--prg", "16"],
            vec!["-"],
            vec!["missing", "--chr"],
        ] {
            assert!(parse_arguments(args.into_iter().map(OsString::from)).is_err());
        }
    }

    #[test]
    #[ignore = "requires Linux, ca65 and ld65"]
    fn failed_os_entropy_only_fails_when_bang_executes() {
        let temp = TempDir::new().unwrap();
        let run = |name: &str, source: &[u8]| {
            let path = temp.0.join(name);
            fs::write(&path, source).unwrap();
            execute_with_provider(
                Arguments {
                    source: path,
                    runtime_input: None,
                    cycle_limit: Some(200_000_000),
                    seed: None,
                    interactive: false,
                    raw_tty: false,
                    nes: nes_config::Unresolved::default(),
                },
                || Err(io::Error::other("injected entropy failure")),
            )
            .map(|result| match result {
                Execution::Run(output) => output,
                Execution::NesBuilt(_) => panic!("unexpected NES build"),
            })
            .unwrap()
        };
        assert_eq!(run("unused.vtl", b"A=1").status, 0);
        assert_eq!(run("used.vtl", b"A=! ?=A").status, 5);
        assert_eq!(run("compile-error.vtl", b"A=").status, 130);
    }

    #[test]
    fn missing_tool_error_includes_build_stage() {
        let error = run_tool("vtlxx-no-such-tool", "assemble", &[], &[]).unwrap_err();
        assert!(error.contains("assemble"));
        assert!(error.contains("vtlxx-no-such-tool"));
    }
}
