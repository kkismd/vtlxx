use crate::{chr, product::Completed};
use std::{
    fs,
    io::{self, Write},
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

/// Only a preflight check; concurrent mutation by another process is outside the contract.
pub(crate) fn destination<'a>(
    path: &Path,
    inputs: impl Iterator<Item = &'a Path>,
) -> io::Result<PathBuf> {
    let invalid = |s| io::Error::new(io::ErrorKind::InvalidInput, s);
    if !cfg!(target_os = "linux") {
        return Err(io::Error::new(
            io::ErrorKind::Unsupported,
            "single-file replacement not supported on this platform",
        ));
    }
    let name = path
        .file_name()
        .ok_or_else(|| invalid("missing output file name"))?;
    if path.as_os_str().as_encoded_bytes().ends_with(b"/")
        || path.as_os_str().as_encoded_bytes().ends_with(b"/.")
    {
        return Err(invalid("expected an output file, not a directory"));
    }
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."))
        .canonicalize()?;
    if !parent.is_dir() {
        return Err(invalid("output parent is not a directory"));
    }
    let out = parent.join(name);
    match fs::symlink_metadata(&out) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => {}
        Err(e) => return Err(e),
        Ok(_) => {
            let canonical = out.canonicalize()?; // also reject dangling links
            let metadata = fs::metadata(&canonical)?;
            if !metadata.is_file() {
                return Err(invalid("output is not a regular file"));
            }
            for input in inputs {
                if input == canonical || same_file(&fs::metadata(input)?, &metadata) {
                    return Err(invalid("output is also an input file"));
                }
            }
        }
    }
    Ok(out)
}
#[cfg(unix)]
fn same_file(a: &fs::Metadata, b: &fs::Metadata) -> bool {
    use std::os::unix::fs::MetadataExt;
    (a.dev(), a.ino()) == (b.dev(), b.ino())
}
#[cfg(not(unix))]
fn same_file(_: &fs::Metadata, _: &fs::Metadata) -> bool {
    false
}

#[cfg(target_os = "linux")]
fn close(file: fs::File) -> io::Result<()> {
    use std::os::fd::IntoRawFd;
    unsafe extern "C" {
        fn close(fd: std::os::raw::c_int) -> std::os::raw::c_int;
    }
    // SAFETY: ownership transferred exactly once; never retry close on Linux, even on EINTR.
    if unsafe { close(file.into_raw_fd()) } == 0 {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}
#[cfg(not(target_os = "linux"))]
fn close(_: fs::File) -> io::Result<()> {
    Err(io::Error::new(
        io::ErrorKind::Unsupported,
        "checked close not implemented on this platform",
    ))
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Stage {
    Create,
    Write,
    Close,
    Rename,
}
pub(crate) enum Mirroring {
    Vertical,
    Horizontal,
}
pub(crate) enum Package {
    Prg,
    Nes(Mirroring, Box<[u8; chr::SIZE]>),
}
/// A package describes requested host assets, not an output capability: callers must also
/// supply a PRG accepted by the compiler product's completion gate.
pub(crate) fn publish(out: &Path, package: Package, prg: Completed<'_>) -> io::Result<()> {
    match package {
        Package::Prg => replace(out, prg.bytes(), |_| Ok(())),
        Package::Nes(mirror, chr) => {
            let mut rom = Vec::with_capacity(16 + 32768 + chr::SIZE);
            rom.extend_from_slice(&[
                b'N',
                b'E',
                b'S',
                0x1a,
                2,
                1,
                u8::from(matches!(mirror, Mirroring::Vertical)),
                8,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
            ]);
            rom.extend_from_slice(prg.bytes());
            rom.extend_from_slice(chr.as_slice());
            replace(out, &rom, |_| Ok(()))
        }
    }
}
// The hook is inert in production; it lets tests fail a single operation without OS-specific
// tricks (disk full, quota limits). No rollback of compiler memory or power-loss durability.
fn replace(out: &Path, bytes: &[u8], at: impl Fn(Stage) -> io::Result<()>) -> io::Result<()> {
    static SEQ: AtomicU64 = AtomicU64::new(0);
    at(Stage::Create)?;
    let (tmp, mut f) = loop {
        let tmp = out.with_file_name(format!(
            ".ugk-{}-{}.tmp",
            std::process::id(),
            SEQ.fetch_add(1, Ordering::Relaxed)
        ));
        if tmp == out {
            continue;
        }
        match fs::OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&tmp)
        {
            Ok(f) => break (tmp, f),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
    };
    let result = (|| {
        at(Stage::Write)?;
        f.write_all(bytes)?;
        close(f)?;
        at(Stage::Close)?;
        at(Stage::Rename)?;
        fs::rename(&tmp, out)
    })();
    if result.is_err() {
        let _ = fs::remove_file(tmp);
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn single_replacement_failure_preserves_old_or_absent() {
        let dir = super::super::host_tests::Scratch::new();
        for len in [32768, 40976] {
            let out = dir.0.join("game");
            let new = vec![42; len];
            for old in [false, true] {
                if old {
                    fs::write(&out, b"old").unwrap();
                }
                for stage in [Stage::Create, Stage::Write, Stage::Close, Stage::Rename] {
                    assert!(
                        replace(&out, &new, |s| if s == stage {
                            Err(io::Error::other("injected"))
                        } else {
                            Ok(())
                        })
                        .is_err()
                    );
                    if old {
                        assert_eq!(fs::read(&out).unwrap(), b"old");
                    } else {
                        assert!(!out.exists());
                    }
                    assert_eq!(fs::read_dir(&dir.0).unwrap().count(), usize::from(old));
                }
            }
            replace(&out, &new, |_| Ok(())).unwrap();
            assert_eq!(fs::read(&out).unwrap(), new);
            fs::remove_file(&out).unwrap();
        }
    }
}
