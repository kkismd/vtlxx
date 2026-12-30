//! Host-only CHR asset input (#1251); unrelated to the UGK source stream.
use std::{
    fs,
    io::{self, BufRead, BufReader, Read},
    path::Path,
};

pub(crate) const SIZE: usize = 8192;

fn input(path: &Path) -> io::Result<fs::File> {
    if !fs::metadata(path)?.is_file() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "expected a regular file",
        ));
    }
    fs::File::open(path)
}

// These private host entry points acquire a production caller with NES packaging (#1335).
#[allow(dead_code)]
pub(crate) fn binary(path: &Path) -> Result<[u8; SIZE], String> {
    let load = || -> io::Result<_> {
        let mut file = input(path)?;
        let mut bytes = [0; SIZE];
        if let Err(e) = file.read_exact(&mut bytes) {
            if e.kind() != io::ErrorKind::UnexpectedEof {
                return Err(e);
            }
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "CHR shorter than 8192 bytes",
            ));
        }
        if file.read(&mut [0])? != 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "CHR longer than 8192 bytes",
            ));
        }
        Ok(bytes)
    };
    load().map_err(|e| format!("{}: {e}", path.display()))
}

#[allow(dead_code)]
pub(crate) fn text(path: &Path) -> Result<[u8; SIZE], String> {
    let file = input(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut reader = BufReader::new(file);
    let mut line = 0;
    let mut buf = Vec::new();
    let mut next = || -> Result<Option<String>, String> {
        line += 1;
        buf.clear();
        if reader
            .read_until(b'\n', &mut buf)
            .map_err(|e| e.to_string())?
            == 0
        {
            return Ok(None);
        }
        let bytes = if let Some(row) = buf.strip_suffix(b"\n") {
            row.strip_suffix(b"\r").unwrap_or(row)
        } else {
            &buf
        };
        if bytes.contains(&b'\r') {
            return Err("bare CR".into());
        }
        if bytes.contains(&0) {
            return Err("NUL byte".into());
        }
        let row = std::str::from_utf8(bytes).map_err(|_| "invalid UTF-8")?;
        if row.starts_with('\u{feff}') {
            return Err("unexpected BOM".into());
        }
        Ok(Some(row.trim_matches([' ', '\t']).to_owned()))
    };
    parse(&mut next).map_err(|e| format!("{}:{line}: {e}", path.display()))
}

fn parse(next: &mut impl FnMut() -> Result<Option<String>, String>) -> Result<[u8; SIZE], String> {
    let mut chr = [0; SIZE];
    let mut defined = [false; SIZE / 16];
    while let Some(header) = next()? {
        if header.is_empty() || header.starts_with('#') {
            continue;
        }
        let mut fields = words(&header);
        let kind = fields.next();
        if !matches!(kind, Some("tile" | "hex")) {
            return Err("expected tile or hex header".into());
        }
        let field = fields.next().ok_or("missing tile position")?;
        if fields.next().is_some() {
            return Err("extra header field".into());
        }
        let (digits, radix) = field.strip_prefix('$').map_or((field, 10), |s| (s, 16));
        if digits.is_empty()
            || !digits
                .bytes()
                .all(|c| c.is_ascii_digit() || (radix == 16 && c.is_ascii_hexdigit()))
        {
            return Err("invalid tile position".into());
        }
        let p = usize::from_str_radix(digits, radix)
            .ok()
            .filter(|&p| p < defined.len())
            .ok_or("tile position exceeds 511")?;
        if defined[p] {
            return Err(format!("duplicate tile position {p}"));
        }
        defined[p] = true;
        let tile = &mut chr[p * 16..][..16];
        if kind == Some("tile") {
            for y in 0..8 {
                let row = next()?.ok_or("expected pixel row, found EOF")?;
                if row.len() != 8 {
                    return Err("expected eight pixels".into());
                }
                for (x, c) in row.bytes().enumerate() {
                    let value = match c {
                        b'.' => 0,
                        b'1'..=b'3' => c - b'0',
                        _ => return Err("invalid pixel (expected .123)".into()),
                    };
                    tile[y] |= (value & 1) << (7 - x);
                    tile[8 + y] |= (value >> 1) << (7 - x);
                }
            }
        } else {
            for plane in tile.as_chunks_mut::<8>().0 {
                let row = next()?.ok_or("expected hex row, found EOF")?;
                let mut fields = words(&row);
                for byte in plane {
                    let field = fields.next().ok_or("expected eight hex bytes")?;
                    if field.len() != 2 || !field.bytes().all(|c| c.is_ascii_hexdigit()) {
                        return Err("expected two hex digits per byte".into());
                    }
                    *byte = u8::from_str_radix(field, 16).expect("validated two hex digits");
                }
                if fields.next().is_some() {
                    return Err("extra hex byte".into());
                }
            }
        }
    }
    Ok(chr)
}

fn words(line: &str) -> impl Iterator<Item = &str> {
    line.split([' ', '\t']).filter(|s| !s.is_empty())
}

#[cfg(test)]
mod tests;
