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

const USAGE: &str = "usage: ugk6502 compile SOURCE --format prg|nes -o OUT [--max-cycles N] [--mirroring vertical|horizontal] [--chr-bin PATH | --chr-text PATH]";
enum Format {
    Prg,
    Nes,
}
enum Chr {
    Bin(PathBuf),
    Text(PathBuf),
}
struct Options {
    input: PathBuf,
    output: PathBuf,
    format: Format,
    mirror: output::Mirroring,
    chr: Option<Chr>,
    max: Option<NonZeroU64>,
}
fn options(mut a: impl Iterator<Item = OsString>) -> Result<Options, String> {
    if a.next().as_deref() != Some("compile".as_ref()) {
        return Err(USAGE.into());
    }
    let value = |a: &mut dyn Iterator<Item = OsString>| {
        a.next()
            .filter(|s| !s.as_encoded_bytes().starts_with(b"-") && !s.is_empty())
    };
    let input = value(&mut a).ok_or(USAGE)?;
    let (mut format, mut mirror, mut chr, mut output, mut max) = (None, None, None, None, None);
    while let Some(opt) = a.next() {
        match opt.to_str() {
            Some("--format") if format.is_none() => {
                format = Some(match value(&mut a).as_deref().and_then(|s| s.to_str()) {
                    Some("prg") => Format::Prg,
                    Some("nes") => Format::Nes,
                    _ => return Err("--format requires prg or nes".into()),
                });
            }
            Some("--mirroring") if mirror.is_none() => {
                mirror = Some(match value(&mut a).as_deref().and_then(|s| s.to_str()) {
                    Some("vertical") => output::Mirroring::Vertical,
                    Some("horizontal") => output::Mirroring::Horizontal,
                    _ => return Err("--mirroring requires vertical or horizontal".into()),
                });
            }
            Some("--chr-bin" | "--chr-text") if chr.is_none() => {
                let p = value(&mut a).ok_or("missing CHR input path")?.into();
                chr = Some(if opt == "--chr-bin" {
                    Chr::Bin(p)
                } else {
                    Chr::Text(p)
                });
            }
            Some("-o") if output.is_none() => output = Some(value(&mut a).ok_or("missing -o OUT")?),
            Some("--max-cycles") if max.is_none() => {
                max = Some(
                    value(&mut a)
                        .and_then(|n| {
                            let s = n.to_str()?;
                            s.bytes()
                                .all(|b| b.is_ascii_digit())
                                .then(|| s.parse().ok())
                                .flatten()
                        })
                        .ok_or("--max-cycles requires a positive integer")?,
                );
            }
            _ => {
                return Err(format!(
                    "unknown, repeated or unsupported option {opt:?}; {USAGE}"
                ));
            }
        }
    }
    let format = format.ok_or("explicit --format prg or nes required")?;
    if matches!(format, Format::Prg) && (chr.is_some() || mirror.is_some()) {
        return Err("unsupported option for --format prg: CHR and mirroring require NES".into());
    }
    Ok(Options {
        input: input.into(),
        output: output.ok_or("missing -o OUT")?.into(),
        format,
        mirror: mirror.unwrap_or(output::Mirroring::Vertical),
        chr,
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
    let mut chr_path = None;
    let package = match o.format {
        Format::Prg => output::Package::Prg,
        Format::Nes => {
            let bytes = match o.chr {
                None => [0; crate::chr::SIZE],
                Some(asset) => {
                    let (path, text) = match asset {
                        Chr::Bin(p) => (p, false),
                        Chr::Text(p) => (p, true),
                    };
                    let canonical = path
                        .canonicalize()
                        .map_err(|e| format!("host error: {}: {e}", path.display()))?;
                    let loaded = if text {
                        crate::chr::text(&path)
                    } else {
                        crate::chr::binary(&path)
                    }
                    .map_err(|e| format!("host error: {e}"))?;
                    chr_path = Some(canonical);
                    loaded
                }
            };
            output::Package::Nes(o.mirror, Box::new(bytes))
        }
    };
    let out = output::destination(&o.output, flat.paths().chain(chr_path.as_deref()))
        .map_err(|e| format!("host error: output {}: {e}", o.output.display()))?;
    let built;
    let (image, rt) = if let Some(test_pair) = compiler {
        test_pair
    } else {
        built = crate::product::compiler().map_err(report_fault)?;
        (&built.0, built.1)
    };
    let stopped = run(image, flat.bytes().iter().copied().map(Ok), o.max);
    finish(&flat, &out, package, rt, stopped)
}

pub(super) fn finish(
    flat: &Flat,
    out: &Path,
    package: output::Package,
    rt: Runtime,
    stopped: Result<Stop, Fault>,
) -> Result<(), String> {
    let stop = stopped.map_err(report_fault)?;
    output::publish(out, package, validate(&stop, flat, rt)?)
        .map_err(|e| format!("host error: output {}: {e}", out.display()))
}
