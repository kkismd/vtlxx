use std::fs::{self, File, OpenOptions};
use std::io::{self, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

const CHR_SIZE: usize = 8192;
static NEXT_TEMP: AtomicU64 = AtomicU64::new(0);

pub(super) fn read_chr(path: &Path) -> Result<Vec<u8>, String> {
    let file = File::open(path).map_err(|e| format!("cannot open CHR {}: {e}", path.display()))?;
    let mut bytes = Vec::with_capacity(CHR_SIZE + 1);
    file.take((CHR_SIZE + 1) as u64)
        .read_to_end(&mut bytes)
        .map_err(|e| format!("cannot read CHR {}: {e}", path.display()))?;
    if bytes.len() != CHR_SIZE {
        return Err(format!(
            "CHR must be exactly {CHR_SIZE} bytes: {}",
            path.display()
        ));
    }
    Ok(bytes)
}

fn parent(path: &Path) -> &Path {
    path.parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."))
}

pub(super) fn check_output(path: &Path) -> Result<(), String> {
    let directory = parent(path);
    let metadata = fs::metadata(directory).map_err(|e| {
        format!(
            "cannot access output directory {}: {e}",
            directory.display()
        )
    })?;
    if !metadata.is_dir() {
        return Err(format!(
            "output parent is not a directory: {}",
            directory.display()
        ));
    }
    match fs::symlink_metadata(path) {
        Ok(_) => Err(format!("output already exists: {}", path.display())),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(format!("cannot inspect output {}: {e}", path.display())),
    }
}

fn create_temp_with<F>(output: &Path, mut name: F) -> io::Result<(PathBuf, File)>
where
    F: FnMut() -> String,
{
    for _ in 0..128 {
        let candidate = name();
        if output.file_name() == Some(std::ffi::OsStr::new(&candidate)) {
            continue;
        }
        let path = parent(output).join(candidate);
        match OpenOptions::new().write(true).create_new(true).open(&path) {
            Ok(file) => return Ok((path, file)),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
    }
    Err(io::Error::new(
        io::ErrorKind::AlreadyExists,
        "temporary name collisions",
    ))
}

fn create_temp(output: &Path) -> io::Result<(PathBuf, File)> {
    create_temp_with(output, || {
        format!(
            ".vtlxx-{}-{}.tmp",
            std::process::id(),
            NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
        )
    })
}

fn cleanup_error(path: &Path, original: String) -> String {
    match fs::remove_file(path) {
        Ok(()) => original,
        Err(e) => format!(
            "{original}; cannot remove temporary file {}: {e}",
            path.display()
        ),
    }
}

// The injected steps allow tests to exercise failures through the same publication path.
fn publish_with<W, B>(
    path: &Path,
    bytes: &[u8],
    write: W,
    before_link: B,
) -> Result<Option<String>, String>
where
    W: FnOnce(&mut File, &[u8]) -> io::Result<()>,
    B: FnOnce() -> io::Result<()>,
{
    let (temp, mut file) = create_temp(path).map_err(|e| {
        format!(
            "cannot create temporary output in {}: {e}",
            parent(path).display()
        )
    })?;
    let result = write(&mut file, bytes).and_then(|()| file.flush());
    drop(file);
    if let Err(e) = result {
        return Err(cleanup_error(
            &temp,
            format!("cannot write temporary output {}: {e}", temp.display()),
        ));
    }
    let result = before_link().and_then(|()| fs::hard_link(&temp, path));
    if let Err(e) = result {
        return Err(cleanup_error(
            &temp,
            format!("cannot publish output {}: {e}", path.display()),
        ));
    }
    Ok(fs::remove_file(&temp).err().map(|e| {
        format!(
            "cannot remove temporary file {} after publication: {e}",
            temp.display()
        )
    }))
}

pub(super) fn publish(path: &Path, bytes: &[u8]) -> Result<Option<String>, String> {
    publish_with(path, bytes, |file, bytes| file.write_all(bytes), || Ok(()))
}

#[cfg(test)]
mod tests {
    use super::*;

    struct Directory(PathBuf);
    impl Directory {
        fn new() -> Self {
            let path = std::env::temp_dir().join(format!(
                "vtlxx-publish-test-{}-{}",
                std::process::id(),
                NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for Directory {
        fn drop(&mut self) {
            fs::remove_dir_all(&self.0).unwrap();
        }
    }

    #[test]
    fn publishes_complete_bytes_and_removes_temporary_name() {
        let dir = Directory::new();
        let output = dir.0.join("out.nes");
        check_output(&output).unwrap();
        assert_eq!(publish(&output, b"complete").unwrap(), None);
        assert_eq!(fs::read(&output).unwrap(), b"complete");
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
    }

    #[test]
    fn competing_output_is_preserved_and_temporary_file_is_removed() {
        let dir = Directory::new();
        let output = dir.0.join("out.nes");
        check_output(&output).unwrap();
        let error = publish_with(
            &output,
            b"rom",
            |f, b| f.write_all(b),
            || fs::write(&output, b"competitor"),
        )
        .unwrap_err();
        assert!(error.contains("cannot publish"));
        assert_eq!(fs::read(&output).unwrap(), b"competitor");
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
    }

    #[test]
    fn partial_write_and_link_failure_leave_no_output_or_temporary_file() {
        let dir = Directory::new();
        let output = dir.0.join("out.nes");
        let error = publish_with(
            &output,
            b"rom",
            |f, b| {
                f.write_all(&b[..1])?;
                Err(io::Error::other("write failure"))
            },
            || Ok(()),
        )
        .unwrap_err();
        assert!(error.contains("write failure"));
        assert!(!output.exists());
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 0);
        let error = publish_with(
            &output,
            b"rom",
            |f, b| f.write_all(b),
            || Err(io::Error::other("link failure")),
        )
        .unwrap_err();
        assert!(error.contains("link failure"));
        assert!(!output.exists());
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 0);
    }

    #[test]
    fn temporary_collision_does_not_modify_other_file() {
        let dir = Directory::new();
        let existing = dir.0.join("collision");
        fs::write(&existing, b"other").unwrap();
        let mut names = ["collision", "own"].into_iter();
        let (path, file) =
            create_temp_with(&dir.0.join("out"), || names.next().unwrap().to_owned()).unwrap();
        drop(file);
        assert_eq!(fs::read(&existing).unwrap(), b"other");
        assert_eq!(path, dir.0.join("own"));
    }

    #[test]
    fn temporary_name_never_creates_the_final_output() {
        let dir = Directory::new();
        let output = dir.0.join("final.nes");
        let mut names = ["final.nes", "own"].into_iter();
        let (path, file) = create_temp_with(&output, || names.next().unwrap().to_owned()).unwrap();
        assert!(!output.exists());
        assert_eq!(path, dir.0.join("own"));
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
        drop(file);
    }
}
