//! CLI and publication gate. Only checked guest output is publishable.
use crate::{
    Fault, Image, Stop, output,
    product::{Runtime, report_fault, validate},
    run,
    source::Flat,
};
use std::{
    ffi::OsString,
    num::NonZeroU64,
    path::{Path, PathBuf},
};

const USAGE: &str = "usage: ugk6502 compile SOURCE --format prg -o OUT [--max-cycles N]";
struct Options {
    input: PathBuf,
    output: PathBuf,
    max: Option<NonZeroU64>,
}
fn options(mut a: impl Iterator<Item = OsString>) -> Result<Options, String> {
    if a.next().as_deref() != Some("compile".as_ref()) {
        return Err(USAGE.into());
    }
    let input = a.next().ok_or(USAGE)?;
    let mut format = false;
    let mut output = None;
    let mut max = None;
    while let Some(opt) = a.next() {
        match opt.to_str() {
            Some("--format") if !format => {
                if a.next().as_deref() != Some("prg".as_ref()) {
                    return Err("only --format prg is supported".into());
                }
                format = true;
            }
            Some("-o") if output.is_none() => output = Some(a.next().ok_or(USAGE)?),
            Some("--max-cycles") if max.is_none() => {
                max = Some(
                    a.next()
                        .and_then(|n| {
                            let s = n.to_str()?;
                            if !s.bytes().all(|b| b.is_ascii_digit()) {
                                return None;
                            }
                            s.parse().ok()
                        })
                        .ok_or("--max-cycles requires a positive integer")?,
                );
            }
            _ => {
                return Err(format!(
                    "unknown, repeated or unsupported option {:?}; {USAGE}",
                    opt
                ));
            }
        }
    }
    if !format {
        return Err("explicit --format prg required".into());
    }
    Ok(Options {
        input: input.into(),
        output: output.ok_or("missing -o OUT")?.into(),
        max,
    })
}

/// None selects the embedded production link. An injected pair is used by host tests.
/// There is no command line flag or direction in source that can select a fixture compiler.
pub fn compile(
    args: impl Iterator<Item = OsString>,
    compiler: Option<(&Image<'_>, Runtime)>,
) -> Result<(), String> {
    let o = options(args).map_err(|e| format!("host error: {e}"))?;
    let flat = Flat::load(&o.input).map_err(|e| format!("host error: {e}"))?;
    let out = output::destination(&o.output, &flat)
        .map_err(|e| format!("host error: output {}: {e}", o.output.display()))?;
    let built;
    let (image, rt) = if let Some(test_pair) = compiler {
        test_pair
    } else {
        built = crate::product::compiler().map_err(report_fault)?;
        (&built.0, built.1)
    };
    let stopped = run(image, flat.bytes().iter().copied().map(Ok), o.max);
    finish(&flat, &out, rt, stopped)
}

pub(super) fn finish(
    flat: &Flat,
    out: &Path,
    rt: Runtime,
    stopped: Result<Stop, Fault>,
) -> Result<(), String> {
    let stop = stopped.map_err(report_fault)?;
    output::publish(out, validate(&stop, flat, rt)?)
        .map_err(|e| format!("host error: output {}: {e}", out.display()))
}
