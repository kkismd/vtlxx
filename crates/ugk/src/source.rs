//! Host-only directive framing. No tokenization of compiler input.
use std::{
    collections::HashMap,
    fs,
    ops::Range,
    path::{Path, PathBuf},
};

#[derive(Debug)]
struct Origin {
    path: PathBuf,
    lines: Vec<usize>,
    len: usize,
}

impl Origin {
    fn new(path: PathBuf, bytes: &[u8]) -> Self {
        let lines = std::iter::once(0)
            .chain(
                bytes
                    .iter()
                    .enumerate()
                    .filter(|(_, b)| **b == b'\n')
                    .map(|(i, _)| i + 1),
            )
            .collect();
        Self {
            path,
            lines,
            len: bytes.len(),
        }
    }
}

#[derive(Debug)]
struct Span {
    start: usize,
    file: usize,
    original: usize,
}

/// An immutable transport snapshot plus the map built from those very bytes.
#[derive(Debug)]
pub struct Flat {
    bytes: Vec<u8>,
    files: Vec<Origin>, // root is first, even when empty
    spans: Vec<Span>,
}

impl Flat {
    pub fn bytes(&self) -> &[u8] {
        &self.bytes
    }
    pub(crate) fn paths(&self) -> impl Iterator<Item = &Path> {
        self.files.iter().map(|f| f.path.as_path())
    }
    pub fn location(&self, offset: u16) -> Option<(&Path, usize, usize)> {
        let offset = usize::from(offset);
        let (index, raw) = match offset.cmp(&self.bytes.len()) {
            std::cmp::Ordering::Greater => return None,
            std::cmp::Ordering::Equal => (0, self.files[0].len),
            std::cmp::Ordering::Less => {
                let s = &self.spans[self.spans.partition_point(|s| s.start <= offset) - 1];
                (s.file, s.original + (offset - s.start))
            }
        };
        let f = &self.files[index];
        let line = f.lines.partition_point(|&start| start <= raw);
        Some((&f.path, line, raw - f.lines[line - 1] + 1))
    }
    fn append(&mut self, file: usize, original: usize, bytes: &[u8]) -> Result<(), String> {
        if bytes.is_empty() {
            return Ok(());
        }
        if bytes.len() > 65535 - self.bytes.len() {
            return Err("flat source exceeds 65535 bytes".into());
        }
        self.spans.push(Span {
            start: self.bytes.len(),
            file,
            original,
        });
        self.bytes.extend_from_slice(bytes);
        Ok(())
    }
    // Lower-level caller already resolved imports: bytes and offsets are identical.
    pub fn identity(path: PathBuf, bytes: Vec<u8>) -> Result<Self, String> {
        check_bom(&path, &bytes)?;
        if bytes.len() > 65535 {
            return Err("flat source exceeds 65535 bytes".into());
        }
        Ok(Self {
            files: vec![Origin::new(path, &bytes)],
            bytes,
            spans: vec![Span {
                start: 0,
                file: 0,
                original: 0,
            }],
        })
    }
    pub fn load(root: &Path) -> Result<Self, String> {
        enum Visit {
            Enter(PathBuf),
            Leave(usize, Vec<u8>, Vec<Range<usize>>),
        }
        let mut flat = Self {
            bytes: vec![],
            files: vec![],
            spans: vec![],
        };
        let mut visited = HashMap::<PathBuf, bool>::new(); // false = on DFS path
        let mut work = vec![Visit::Enter(root.into())];
        let mut previous = None::<usize>;
        while let Some(item) = work.pop() {
            match item {
                Visit::Enter(request) => {
                    let path = fs::canonicalize(&request)
                        .map_err(|e| format!("{}: {e}", request.display()))?;
                    match visited.get(&path) {
                        Some(true) => continue,
                        Some(false) => return Err(format!("import cycle: {}", path.display())),
                        None => {}
                    }
                    if !fs::metadata(&path).map_err(|e| e.to_string())?.is_file() {
                        return Err(format!("not a regular input: {}", path.display()));
                    }
                    let bytes = fs::read(&path).map_err(|e| format!("{}: {e}", path.display()))?;
                    check_bom(&path, &bytes)?;
                    let (imports, keep) = scan(&path, &bytes)?;
                    visited.insert(path.clone(), false);
                    let f = flat.files.len();
                    flat.files.push(Origin::new(path, &bytes));
                    work.push(Visit::Leave(f, bytes, keep));
                    work.extend(imports.into_iter().rev().map(Visit::Enter));
                }
                Visit::Leave(f, bytes, keep) => {
                    if !keep.is_empty() {
                        if let Some(last) = previous
                            && !flat.bytes.ends_with(b"\n")
                        {
                            // Don't accidentally turn an invalid lone CR into a valid CRLF.
                            if flat.bytes.ends_with(b"\r") {
                                return Err(format!(
                                    "{}: lone CR at import boundary",
                                    flat.files[last].path.display()
                                ));
                            }
                            flat.append(last, flat.files[last].len, b"\n")?;
                        }
                        for r in keep {
                            flat.append(f, r.start, &bytes[r])?;
                        }
                        previous = Some(f);
                    }
                    visited.insert(flat.files[f].path.clone(), true);
                }
            }
        }
        Ok(flat)
    }
}

fn check_bom(path: &Path, bytes: &[u8]) -> Result<(), String> {
    if bytes.starts_with(&[0xef, 0xbb, 0xbf]) {
        Err(format!("{}: UTF-8 BOM not allowed", path.display()))
    } else {
        Ok(())
    }
}

fn hspace(b: u8) -> bool {
    matches!(b, b' ' | b'\t')
}
fn import(line: &[u8]) -> Option<&str> {
    let rest = line.strip_prefix(b"#@import")?;
    if !rest.first().copied().is_some_and(hspace) {
        return None;
    }
    let rest = trim_h(rest).strip_prefix(b"\"")?;
    let pos = rest.iter().position(|&b| b == b'"')?;
    if !rest[pos + 1..].iter().copied().all(hspace) {
        return None;
    }
    let name = std::str::from_utf8(&rest[..pos]).ok()?;
    let b = name.as_bytes();
    if name.is_empty()
        || name.starts_with('/')
        || name.contains('\\')
        || name.chars().any(char::is_control)
        || (b.len() >= 2 && b[0].is_ascii_alphabetic() && b[1] == b':')
        || name.split_once(':').is_some_and(|(scheme, _)| {
            !scheme.is_empty()
                && scheme.as_bytes()[0].is_ascii_alphabetic()
                && scheme
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"+-.".contains(&b))
        })
    {
        return None;
    }
    Some(name)
}

fn trim_h(s: &[u8]) -> &[u8] {
    &s[s.iter().position(|&b| !hspace(b)).unwrap_or(s.len())..]
}

type Scanned = (Vec<PathBuf>, Vec<Range<usize>>);
fn scan(path: &Path, bytes: &[u8]) -> Result<Scanned, String> {
    let mut deps = vec![];
    let mut keep = vec![];
    let mut header = true;
    let mut pos = 0;
    let mut start = 0;
    for (i, line) in bytes.split_inclusive(|&b| b == b'\n').enumerate() {
        let content = match line.strip_suffix(b"\n") {
            Some(s) => s.strip_suffix(b"\r").unwrap_or(s),
            None => line,
        };
        let text = trim_h(content);
        if text.starts_with(b"#@") {
            let name = header.then(|| import(text)).flatten().ok_or_else(|| {
                format!(
                    "{}:{}: misplaced or malformed host directive",
                    path.display(),
                    i + 1
                )
            })?;
            deps.push(path.parent().unwrap().join(name));
            if start < pos {
                keep.push(start..pos);
            }
            start = pos + content.len(); // leave LF / both bytes of CRLF untouched
        } else if !text.is_empty() && !text.starts_with(b"#") {
            header = false;
        }
        pos += line.len();
    }
    if start < bytes.len() {
        keep.push(start..bytes.len());
    }
    Ok((deps, keep))
}
