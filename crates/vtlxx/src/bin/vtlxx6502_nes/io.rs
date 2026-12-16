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

fn create_temp_with<F>(output: &Path, mut name: F) -> io::Result<PathBuf>
where
    F: FnMut() -> String,
{
    for _ in 0..128 {
        let candidate = name();
        if same_candidate(output, &candidate) {
            continue;
        }
        let path = parent(output).join(candidate);
        match fs::create_dir(&path) {
            Ok(()) => return Ok(path),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
    }
    Err(io::Error::new(
        io::ErrorKind::AlreadyExists,
        "temporary name collisions",
    ))
}

fn same_candidate(output: &Path, candidate: &str) -> bool {
    let Some(name) = output.file_name() else {
        return false;
    };
    #[cfg(windows)]
    {
        name == std::ffi::OsStr::new(candidate)
            || name.to_str().is_some_and(|name| {
                name.trim_end_matches(['.', ' '])
                    .eq_ignore_ascii_case(candidate)
            })
    }
    #[cfg(not(windows))]
    {
        name == std::ffi::OsStr::new(candidate)
    }
}

fn create_temp(output: &Path) -> io::Result<PathBuf> {
    create_temp_with(output, || {
        format!(
            ".vtlxx-{}-{}.tmp",
            std::process::id(),
            NEXT_TEMP.fetch_add(1, Ordering::Relaxed)
        )
    })
}

fn cleanup(dir: &Path, file: Option<&Path>) -> Option<String> {
    let mut errors = Vec::new();
    if let Some(file) = file
        && let Err(e) = fs::remove_file(file)
    {
        errors.push(format!(
            "cannot remove temporary file {}: {e}",
            file.display()
        ));
    }
    if let Err(e) = fs::remove_dir(dir) {
        errors.push(format!(
            "cannot remove temporary directory {}: {e}",
            dir.display()
        ));
    }
    (!errors.is_empty()).then(|| errors.join("; "))
}

fn cleanup_error(dir: &Path, file: Option<&Path>, original: String) -> String {
    match cleanup(dir, file) {
        Some(error) => format!("{original}; {error}"),
        None => original,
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
    publish_named_with(path, bytes, || create_temp(path), write, before_link)
}

fn publish_named_with<N, W, B>(
    path: &Path,
    bytes: &[u8],
    make_dir: N,
    write: W,
    before_link: B,
) -> Result<Option<String>, String>
where
    N: FnOnce() -> io::Result<PathBuf>,
    W: FnOnce(&mut File, &[u8]) -> io::Result<()>,
    B: FnOnce() -> io::Result<()>,
{
    #[cfg(windows)]
    if path
        .file_name()
        .and_then(|n| n.to_str())
        .is_some_and(|n| n.contains(':'))
    {
        return Err(format!("unsupported output name: {}", path.display()));
    }
    let dir = make_dir().map_err(|e| {
        format!(
            "cannot create temporary output in {}: {e}",
            parent(path).display()
        )
    })?;
    if let Err(error) = check_output(path) {
        return Err(cleanup_error(&dir, None, error));
    }
    let temp = dir.join("rom.tmp");
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .open(&temp)
        .map_err(|e| {
            cleanup_error(
                &dir,
                None,
                format!("cannot create temporary output {}: {e}", temp.display()),
            )
        })?;
    let result = write(&mut file, bytes).and_then(|()| file.flush());
    drop(file);
    if let Err(e) = result {
        return Err(cleanup_error(
            &dir,
            Some(&temp),
            format!("cannot write temporary output {}: {e}", temp.display()),
        ));
    }
    let result = before_link().and_then(|()| fs::hard_link(&temp, path));
    if let Err(e) = result {
        return Err(cleanup_error(
            &dir,
            Some(&temp),
            format!("cannot publish output {}: {e}", path.display()),
        ));
    }
    Ok(cleanup(&dir, Some(&temp)))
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
        let path =
            create_temp_with(&dir.0.join("out"), || names.next().unwrap().to_owned()).unwrap();
        assert_eq!(fs::read(&existing).unwrap(), b"other");
        assert_eq!(path, dir.0.join("own"));
    }

    #[test]
    fn existing_temporary_directory_and_contents_are_preserved() {
        let dir = Directory::new();
        let existing = dir.0.join("collision");
        fs::create_dir(&existing).unwrap();
        fs::write(existing.join("rom.tmp"), b"other").unwrap();
        let output = dir.0.join("out.nes");
        let mut names = ["collision", "own"].into_iter();
        let result = publish_named_with(
            &output,
            b"complete",
            || create_temp_with(&output, || names.next().unwrap().to_owned()),
            |file, bytes| file.write_all(bytes),
            || Ok(()),
        );
        assert_eq!(result.unwrap(), None);
        assert_eq!(fs::read(&output).unwrap(), b"complete");
        assert_eq!(fs::read(existing.join("rom.tmp")).unwrap(), b"other");
        assert!(!dir.0.join("own").exists());
    }

    #[test]
    fn temporary_name_never_creates_the_final_output() {
        let dir = Directory::new();
        let output = dir.0.join("final.nes");
        let mut names = ["final.nes", "own"].into_iter();
        let path = create_temp_with(&output, || names.next().unwrap().to_owned()).unwrap();
        assert!(!output.exists());
        assert_eq!(path, dir.0.join("own"));
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
    }

    #[test]
    fn candidate_selection_and_partial_write_use_real_publication_path() {
        let dir = Directory::new();
        let output = dir.0.join("final.nes");
        let mut names = ["final.nes", "work"].into_iter();
        let result = publish_named_with(
            &output,
            b"complete",
            || create_temp_with(&output, || names.next().unwrap().to_owned()),
            |file, bytes| {
                file.write_all(&bytes[..1])?;
                assert_eq!(
                    fs::symlink_metadata(&output).unwrap_err().kind(),
                    io::ErrorKind::NotFound
                );
                file.write_all(&bytes[1..])
            },
            || Ok(()),
        );
        assert_eq!(result.unwrap(), None);
        assert_eq!(fs::read(&output).unwrap(), b"complete");
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
    }

    #[test]
    fn output_appearing_after_directory_creation_prevents_write() {
        let dir = Directory::new();
        let output = dir.0.join("out.nes");
        let result = publish_named_with(
            &output,
            b"rom",
            || {
                let work = create_temp_with(&output, || "work".to_owned())?;
                fs::write(&output, b"competitor")?;
                Ok(work)
            },
            |_, _| panic!("write must not run"),
            || Ok(()),
        );
        assert!(result.unwrap_err().contains("output already exists"));
        assert_eq!(fs::read(&output).unwrap(), b"competitor");
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
    }

    #[test]
    fn output_resolving_to_owned_directory_prevents_write_and_cleans_up() {
        let dir = Directory::new();
        let output = dir.0.join("alias");
        let result = publish_named_with(
            &output,
            b"rom",
            || {
                fs::create_dir(&output)?;
                Ok(output.clone())
            },
            |_, _| panic!("write must not run"),
            || Ok(()),
        );
        assert!(result.unwrap_err().contains("output already exists"));
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 0);
    }

    #[cfg(windows)]
    #[test]
    fn windows_aliases_are_avoided_before_writing() {
        let dir = Directory::new();
        for suffix in ["", ".", " "] {
            let output = dir.0.join(format!("WORK{suffix}"));
            let probe = dir.0.join("work");
            fs::create_dir(&probe).unwrap();
            assert!(
                fs::symlink_metadata(&output).unwrap().is_dir(),
                "alias unavailable: {}",
                output.display()
            );
            fs::remove_dir(&probe).unwrap();
            let mut names = ["work", "other"].into_iter();
            let result = publish_named_with(
                &output,
                b"rom",
                || create_temp_with(&output, || names.next().unwrap().to_owned()),
                |f, b| {
                    f.write_all(&b[..1])?;
                    assert_eq!(
                        fs::symlink_metadata(&output).unwrap_err().kind(),
                        io::ErrorKind::NotFound
                    );
                    f.write_all(&b[1..])
                },
                || Ok(()),
            );
            assert_eq!(result.unwrap(), None);
            assert_eq!(fs::read(&output).unwrap(), b"rom");
            fs::remove_file(&output).unwrap();
        }
    }

    #[cfg(windows)]
    #[test]
    fn windows_short_alias_is_rechecked_before_write() {
        use std::os::windows::ffi::{OsStrExt, OsStringExt};
        #[link(name = "kernel32")]
        unsafe extern "system" {
            fn GetShortPathNameW(long: *const u16, short: *mut u16, size: u32) -> u32;
        }
        let dir = Directory::new();
        let work = dir.0.join("long-temporary-directory-name");
        fs::create_dir(&work).unwrap();
        let input: Vec<u16> = work.as_os_str().encode_wide().chain(Some(0)).collect();
        let mut short = vec![0u16; 32768];
        let length =
            unsafe { GetShortPathNameW(input.as_ptr(), short.as_mut_ptr(), short.len() as u32) }
                as usize;
        assert!(length > 0 && length < short.len());
        let output = PathBuf::from(std::ffi::OsString::from_wide(&short[..length]));
        if output.file_name() == work.file_name() {
            eprintln!("8.3 alias unavailable on test volume");
            return;
        }
        assert!(fs::symlink_metadata(&output).unwrap().is_dir());
        fs::remove_dir(&work).unwrap();
        let result = publish_named_with(
            &output,
            b"rom",
            || {
                fs::create_dir(&work)?;
                assert!(fs::symlink_metadata(&output).unwrap().is_dir());
                Ok(work.clone())
            },
            |_, _| panic!("write must not run"),
            || Ok(()),
        );
        assert!(result.unwrap_err().contains("output already exists"));
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 0);
    }

    #[cfg(windows)]
    #[test]
    fn windows_stream_output_is_rejected_without_writing() {
        let dir = Directory::new();
        let base = dir.0.join("existing");
        fs::write(&base, b"original").unwrap();
        let output = dir.0.join("existing:stream");
        assert_eq!(
            fs::read(&output).unwrap_err().kind(),
            io::ErrorKind::NotFound
        );
        assert!(publish(&output, b"rom").is_err());
        assert_eq!(
            fs::read(&output).unwrap_err().kind(),
            io::ErrorKind::NotFound
        );
        fs::write(&output, b"stream data").unwrap();
        assert!(publish(&output, b"rom").is_err());
        assert_eq!(fs::read(&output).unwrap(), b"stream data");
        assert_eq!(fs::read(&base).unwrap(), b"original");
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
    }
}
