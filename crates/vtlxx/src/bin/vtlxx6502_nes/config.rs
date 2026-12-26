use std::ffi::{OsStr, OsString};
use std::path::{Path, PathBuf};

#[derive(Debug, Default)]
pub(super) struct Unresolved {
    target: Option<()>,
    prg: Option<()>,
    chr: Option<PathBuf>,
    mirroring: Option<Mirroring>,
    nmi: Option<String>,
    output: Option<PathBuf>,
}

#[derive(Debug, PartialEq, Eq)]
pub(super) enum Mirroring {
    Horizontal,
    Vertical,
}

#[derive(Debug, PartialEq, Eq)]
pub(super) struct NesConfig {
    pub target: (),
    pub prg: u8,
    pub chr: PathBuf,
    pub mirroring: Mirroring,
    pub nmi: Option<String>,
    pub output: PathBuf,
    pub compile_limit: Option<u32>,
}

impl Unresolved {
    pub fn set(&mut self, key: &str, value: &OsStr) -> Result<(), String> {
        let invalid = || format!("invalid {key} value");
        match key {
            "target" => {
                if self.target.is_some() {
                    return Err("duplicate target".into());
                }
                if value != "nes-nrom" {
                    return Err(invalid());
                }
                self.target = Some(());
            }
            "prg" => {
                if self.prg.is_some() {
                    return Err("duplicate prg".into());
                }
                if value != "32" {
                    return Err(invalid());
                }
                self.prg = Some(());
            }
            "chr" | "output" => {
                let slot = if key == "chr" {
                    &mut self.chr
                } else {
                    &mut self.output
                };
                if slot.is_some() {
                    return Err(format!("duplicate {key}"));
                }
                if value.is_empty() {
                    return Err(invalid());
                }
                *slot = Some(value.into());
            }
            "mirroring" => {
                if self.mirroring.is_some() {
                    return Err("duplicate mirroring".into());
                }
                self.mirroring = Some(match value.to_str() {
                    Some("horizontal") => Mirroring::Horizontal,
                    Some("vertical") => Mirroring::Vertical,
                    _ => return Err(invalid()),
                });
            }
            "nmi" => {
                if self.nmi.is_some() {
                    return Err("duplicate nmi".into());
                }
                let name = value.to_str().ok_or_else(invalid)?;
                if name.is_empty()
                    || name.len() > 8
                    || !name.bytes().all(|b| b.is_ascii_lowercase())
                {
                    return Err(invalid());
                }
                self.nmi = Some(name.to_owned());
            }
            _ => return Err(format!("unknown setting: {key}")),
        }
        Ok(())
    }

    pub fn has_target(&self) -> bool {
        self.target.is_some()
    }
    fn has_nes_options(&self) -> bool {
        self.prg.is_some()
            || self.chr.is_some()
            || self.mirroring.is_some()
            || self.nmi.is_some()
            || self.output.is_some()
    }
}

fn trim_horizontal(mut bytes: &[u8]) -> &[u8] {
    while matches!(bytes.first(), Some(b' ' | b'\t')) {
        bytes = &bytes[1..];
    }
    while matches!(bytes.last(), Some(b' ' | b'\t')) {
        bytes = &bytes[..bytes.len() - 1];
    }
    bytes
}

#[cfg(unix)]
fn path_value(bytes: &[u8]) -> OsString {
    use std::os::unix::ffi::OsStringExt;
    OsString::from_vec(bytes.to_vec())
}
#[cfg(not(unix))]
fn path_value(bytes: &[u8]) -> OsString {
    OsString::from(String::from_utf8_lossy(bytes).into_owned())
}

pub(super) fn parse_source(source: &[u8]) -> Result<Unresolved, String> {
    let mut result = Unresolved::default();
    for line in source.split(|b| *b == b'\n') {
        let line = line.strip_suffix(b"\r").unwrap_or(line);
        let line = trim_horizontal(line);
        if line.is_empty() {
            continue;
        }
        if !line.starts_with(b";") {
            break;
        }
        if let Some(setting) = line.strip_prefix(b";@") {
            let separator = setting
                .iter()
                .position(|b| matches!(b, b' ' | b'\t'))
                .ok_or("invalid setting syntax")?;
            let key =
                std::str::from_utf8(&setting[..separator]).map_err(|_| "invalid setting key")?;
            if key == "output" {
                return Err("unknown setting: output".into());
            }
            let value = trim_horizontal(&setting[separator..]);
            if value.is_empty() {
                return Err(format!("empty {key} value"));
            }
            result.set(key, &path_value(value))?;
        }
    }
    Ok(result)
}

pub(super) fn resolve(
    cli: Unresolved,
    source_settings: Unresolved,
    source: &Path,
    limit: Option<u32>,
) -> Result<Option<NesConfig>, String> {
    if !cli.has_target() && !source_settings.has_target() {
        if cli.has_nes_options() || source_settings.has_nes_options() {
            return Err("NES options require target nes-nrom".into());
        }
        return Ok(None);
    }
    let chr = match cli.chr {
        Some(path) => path,
        None => {
            let path = source_settings.chr.ok_or("NES target requires chr")?;
            if path.is_absolute() {
                path
            } else {
                source.parent().unwrap_or(Path::new("")).join(path)
            }
        }
    };
    Ok(Some(NesConfig {
        target: (),
        prg: 32,
        chr,
        mirroring: cli
            .mirroring
            .or(source_settings.mirroring)
            .unwrap_or(Mirroring::Horizontal),
        nmi: cli.nmi.or(source_settings.nmi),
        output: cli.output.unwrap_or_else(|| source.with_extension("nes")),
        compile_limit: limit,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn settings(pairs: &[(&str, &str)]) -> Unresolved {
        let mut result = Unresolved::default();
        for (key, value) in pairs {
            result.set(key, OsStr::new(value)).unwrap();
        }
        result
    }

    #[test]
    fn sources_and_cli_resolve_with_precedence_and_paths() {
        let source = Path::new("games/demo.vtl");
        let bytes = b" \r\n\t; comment\r\n ;@target nes-nrom\r\n;@chr assets/my tiles.chr\r\n;@mirroring vertical\r\n;@nmi vblank\r\nA=1\n;@prg invalid\n";
        let parsed = parse_source(bytes).unwrap();
        let expected = NesConfig {
            target: (),
            prg: 32,
            chr: "games/assets/my tiles.chr".into(),
            mirroring: Mirroring::Vertical,
            nmi: Some("vblank".into()),
            output: "games/demo.nes".into(),
            compile_limit: Some(123),
        };
        assert_eq!(
            resolve(Unresolved::default(), parsed, source, Some(123)).unwrap(),
            Some(expected)
        );
        let cli = settings(&[
            ("target", "nes-nrom"),
            ("chr", "cli.chr"),
            ("mirroring", "horizontal"),
            ("nmi", "tick"),
            ("output", "result.nes"),
        ]);
        let parsed = parse_source(bytes).unwrap();
        assert_eq!(
            resolve(cli, parsed, source, None).unwrap(),
            Some(NesConfig {
                target: (),
                prg: 32,
                chr: "cli.chr".into(),
                mirroring: Mirroring::Horizontal,
                nmi: Some("tick".into()),
                output: "result.nes".into(),
                compile_limit: None
            })
        );
        let cli = settings(&[("target", "nes-nrom"), ("chr", "assets.chr")]);
        assert_eq!(
            resolve(
                cli,
                parse_source(b"?=\";@target bad\"\n;@chr ignored\n").unwrap(),
                source,
                Some(10)
            )
            .unwrap()
            .unwrap(),
            NesConfig {
                target: (),
                prg: 32,
                chr: "assets.chr".into(),
                mirroring: Mirroring::Horizontal,
                nmi: None,
                output: "games/demo.nes".into(),
                compile_limit: Some(10)
            }
        );
        assert_eq!(bytes[0], b' ');
    }

    #[test]
    fn rejects_invalid_inputs_even_when_overridden() {
        for source in [
            b";@unknown x".as_slice(),
            b";@target",
            b";@chr \t",
            b";@target bad",
            b";@prg 16",
            b";@mirroring diagonal",
            b";@nmi abc8",
            b";@nmi abcdefghi",
            b";@chr a\n;@chr b",
            b";@output file",
        ] {
            assert!(parse_source(source).is_err(), "{source:?}");
        }
        let mut cli = settings(&[("target", "nes-nrom")]);
        assert!(cli.set("target", OsStr::new("nes-nrom")).is_err());
        assert!(
            resolve(
                settings(&[("chr", "x")]),
                Unresolved::default(),
                Path::new("a.vtl"),
                None
            )
            .is_err()
        );
        assert!(resolve(cli, Unresolved::default(), Path::new("a.vtl"), None).is_err());
    }

    #[test]
    fn cli_and_source_equivalent_and_each_source_is_validated() {
        let path = Path::new("demo.vtl");
        let cli = settings(&[
            ("target", "nes-nrom"),
            ("prg", "32"),
            ("chr", "tiles"),
            ("mirroring", "vertical"),
            ("nmi", "tick"),
        ]);
        let source =
            b";@target nes-nrom\n;@prg 32\n;@chr tiles\n;@mirroring vertical\n;@nmi tick\n";
        assert_eq!(
            resolve(cli, Unresolved::default(), path, None).unwrap(),
            resolve(
                Unresolved::default(),
                parse_source(source).unwrap(),
                path,
                None
            )
            .unwrap()
        );
        for (key, value) in [
            ("target", "nes-nrom"),
            ("prg", "32"),
            ("chr", "x"),
            ("mirroring", "vertical"),
            ("nmi", "tick"),
            ("output", "x"),
        ] {
            let mut cli = settings(&[(key, value)]);
            assert!(cli.set(key, OsStr::new(value)).is_err(), "{key}");
        }
        for (key, value) in [
            ("target", "other"),
            ("prg", "16"),
            ("chr", ""),
            ("mirroring", "other"),
            ("nmi", "bad8"),
        ] {
            assert!(
                Unresolved::default().set(key, OsStr::new(value)).is_err(),
                "{key}"
            );
            let source = format!(";@{key} {value}\n");
            assert!(parse_source(source.as_bytes()).is_err(), "{key}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn preserves_non_utf8_source_path() {
        use std::os::unix::ffi::OsStrExt;
        let config = resolve(
            Unresolved::default(),
            parse_source(b";@target nes-nrom\n;@chr a\xff b\n").unwrap(),
            Path::new("dir/a.vtl"),
            None,
        )
        .unwrap()
        .unwrap();
        assert_eq!(config.chr.as_os_str().as_bytes(), b"dir/a\xff b");
    }
}
