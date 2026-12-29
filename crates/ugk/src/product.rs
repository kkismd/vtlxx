//! Checks the compiler's output, never patches it.
use crate::{Fault, Stop, Terminal, source::Flat};

/// Target CPU addresses from the runtime link; the call labels identify the *low operand*.
/// UGK supplies these from the same assembly as the copied runtime.
#[derive(Clone, Copy)]
pub struct Runtime {
    pub entry_operand: u16,
    pub nmi_operand: u16,
    pub wrapper: u16,
    pub rti_stub: u16,
    pub rts_stub: u16,
    pub irq_stop: u16,
}

// Both artifacts are created in one ld65 invocation in build.rs.
pub(crate) fn compiler() -> Result<(crate::Image<'static>, Runtime), Fault> {
    product_link(
        include_bytes!(concat!(env!("OUT_DIR"), "/compiler.bin")),
        include_str!(concat!(env!("OUT_DIR"), "/compiler.lbl")),
    )
}

fn product_link<'a>(bytes: &'a [u8], labels: &str) -> Result<(crate::Image<'a>, Runtime), Fault> {
    let sym = |name| crate::symbol(labels, name).ok_or(Fault::Image);
    let base = usize::from(crate::START);
    let p0 = sym(".__CODE_SIZE__")?;
    let n0 = sym(".__RESET_SIZE__")?;
    let n1 = sym(".__RUNTIME_SIZE__")?;
    if sym(".compiler_entry")? != base
        || sym(".__CODE_LOAD__")? != base
        || sym(".__CODE_RUN__")? != base
        || !(1..=0x4000).contains(&p0)
        || !(1..=256).contains(&n0)
        || !(1..=256).contains(&n1)
        || bytes.len() > 0x4000
        || p0 + n0 + n1 != bytes.len()
        || sym(".__RESET_LOAD__")? != base + p0
        || sym(".__RUNTIME_LOAD__")? != base + p0 + n0
        || sym(".__RESET_RUN__")? != 0x8000
        || sym(".reset")? != 0x8000
        || sym(".__RUNTIME_RUN__")? != 0x8100
        || sym(".startup")? != 0x8100
    {
        return Err(Fault::Image);
    }
    let target = &bytes[p0 + n0..];
    let address = |name| {
        let a = sym(name)?;
        if !(0x8100..0x8100 + n1).contains(&a) {
            return Err(Fault::Image);
        }
        Ok(a as u16)
    };
    let rt = Runtime {
        entry_operand: address(".entry_operand")?,
        nmi_operand: address(".nmi_operand")?,
        wrapper: address(".wrapper")?,
        rti_stub: address(".rti_stub")?,
        rts_stub: address(".rts_stub")?,
        irq_stop: address(".irq_stop")?,
    };
    let off = |a: u16| usize::from(a - 0x8100);
    for op in [rt.entry_operand, rt.nmi_operand] {
        let i = off(op);
        if i == 0 || i + 1 >= n1 || target[i - 1] != 0x20 {
            return Err(Fault::Image);
        }
    }
    if rt.entry_operand.abs_diff(rt.nmi_operand) < 3
        || target[off(rt.rti_stub)] != 0x40
        || target[off(rt.rts_stub)] != 0x60
    {
        return Err(Fault::Image);
    }
    Ok((crate::Image { bytes }, rt))
}

pub(crate) struct Completed<'a>(&'a [u8]);
impl<'a> Completed<'a> {
    pub(super) fn bytes(self) -> &'a [u8] {
        self.0
    }
}

pub(crate) fn validate<'a>(
    stop: &'a Stop,
    source: &Flat,
    rt: Runtime,
) -> Result<Completed<'a>, String> {
    let (end, entry, nmi) = match stop.terminal {
        Terminal::Generated {
            user_end,
            entry,
            nmi,
        } => (user_end, entry, nmi),
        Terminal::Internal => return Err("compiler internal error 0A".into()),
        Terminal::Diagnostic { code, offset } => {
            let category = match code {
                2 => "syntax",
                3 => "name",
                4 => "semantic",
                5 => "compiler work",
                6 => "target ZP",
                7 => "target RAM",
                8 => "target PRG",
                9 => "target stack",
                11 => "identifier length",
                _ => return Err(metadata()),
            };
            let (path, line, col) = source.location(offset).ok_or_else(metadata)?;
            return Err(format!(
                "compiler error {code:02X} ({category}): {}:{line}:{col} (flat byte {offset})",
                path.display()
            ));
        }
    };
    if stop.consumed != source.bytes().len() {
        return Err(metadata());
    }
    validate_prg(stop.prg_snapshot(), end, entry, nmi, rt)
}
fn metadata() -> String {
    "host error: inconsistent PRG or runtime metadata".into()
}
fn validate_prg(
    prg: &[u8],
    end: u16,
    entry: u16,
    nmi: u16,
    rt: Runtime,
) -> Result<Completed<'_>, String> {
    let index = |a: u16| usize::from(a - 0x8000);
    let runtime = 0x8100..0x8200;
    if prg.len() != 32768
        || !(0x8200..=0xfffa).contains(&end)
        || !(0x8200..end).contains(&entry)
        || (nmi != 0 && !(0x8200..end).contains(&nmi))
        || ![rt.wrapper, rt.rti_stub, rt.rts_stub, rt.irq_stop]
            .into_iter()
            .all(|v| runtime.contains(&v))
        || rt.entry_operand.abs_diff(rt.nmi_operand) < 3
    {
        return Err(metadata());
    }
    let word = |a: u16| u16::from_le_bytes([prg[index(a)], prg[index(a) + 1]]);
    let jsr = |operand: u16, dest: u16| {
        (0x8001..=0x81fe).contains(&operand)
            && prg[index(operand) - 1] == 0x20
            && word(operand) == dest
    };
    if word(0xfffc) != 0x8000
        || word(0xfffe) != rt.irq_stop
        || word(0xfffa) != if nmi == 0 { rt.rti_stub } else { rt.wrapper }
        || !jsr(rt.entry_operand, entry)
        || !jsr(rt.nmi_operand, if nmi == 0 { rt.rts_stub } else { nmi })
        || prg[index(rt.rti_stub)] != 0x40
        || prg[index(rt.rts_stub)] != 0x60
        || prg[index(end)..index(0xfffa)].iter().any(|&b| b != 0)
    {
        return Err(metadata());
    }
    Ok(Completed(prg))
}
pub(super) fn report_fault(f: Fault) -> String {
    format!("host error: {f:?}")
}

#[cfg(test)]
mod tests {
    use super::*;
    // Independent addresses and literal operand/vector bytes; no calls to the validator to build them.
    pub(super) const RT: Runtime = Runtime {
        entry_operand: 0x8104,
        nmi_operand: 0x8143,
        wrapper: 0x8140,
        rti_stub: 0x8161,
        rts_stub: 0x8162,
        irq_stop: 0x8170,
    };
    // Measure the real guest without exposing guest metrics as a new public API.
    #[test]
    fn ug02_example_terminal_cycle_and_transport() {
        let (image, _) = compiler().unwrap();
        let src = include_bytes!("../examples/ug02.ugk");
        let run = |limit| {
            crate::run(
                &image,
                src.iter().copied().map(Ok),
                std::num::NonZeroU64::new(limit),
            )
        };
        let stop = run(0).unwrap();
        assert_eq!(
            stop.terminal,
            Terminal::Generated {
                user_end: 0x8238,
                entry: 0x8200,
                nmi: 0
            }
        );
        assert_eq!(
            run(stop.cycles).unwrap().prg_snapshot(),
            stop.prg_snapshot()
        );
        assert!(matches!(run(stop.cycles - 1), Err(Fault::Timeout)));
        println!("real compiler example: {} cycles", stop.cycles);
        let cut = src.iter().copied().enumerate().map(|(i, b)| {
            if i == src.len() - 1 {
                Err(std::io::Error::other("transport"))
            } else {
                Ok(b)
            }
        });
        assert!(matches!(
            crate::run(&image, cut, None),
            Err(Fault::Transport)
        ));
    }

    #[test]
    fn complete_link_and_copied_template_match() {
        let labels = include_str!(concat!(env!("OUT_DIR"), "/compiler.lbl"));
        let bytes = include_bytes!(concat!(env!("OUT_DIR"), "/compiler.bin"));
        for name in [
            ".compiler_entry",
            ".__CODE_LOAD__",
            ".__CODE_RUN__",
            ".__CODE_SIZE__",
            ".__RESET_LOAD__",
            ".__RESET_RUN__",
            ".__RESET_SIZE__",
            ".__RUNTIME_LOAD__",
            ".__RUNTIME_RUN__",
            ".__RUNTIME_SIZE__",
            ".reset",
            ".startup",
            ".entry_operand",
            ".nmi_operand",
            ".rts_stub",
            ".rti_stub",
            ".wrapper",
            ".irq_stop",
        ] {
            let wrong = labels
                .lines()
                .map(|line| {
                    if line.ends_with(name) {
                        format!("al 00FF00 {name}")
                    } else {
                        line.to_owned()
                    }
                })
                .collect::<Vec<_>>()
                .join("\n");
            assert!(
                matches!(product_link(bytes, &wrong), Err(Fault::Image)),
                "{name}"
            );
        }
        assert!(matches!(
            product_link(&bytes[1..], labels),
            Err(Fault::Image)
        ));
        let (image, rt) = compiler().unwrap();
        let src = b"proc a() {} proc b() {return;} entry b;";
        let stop = crate::run(&image, src.iter().copied().map(Ok), None).unwrap();
        assert_eq!(
            stop.terminal,
            Terminal::Generated {
                user_end: 0x8203,
                entry: 0x8201,
                nmi: 0
            }
        );
        let read = |name: &str| crate::symbol(labels, name).unwrap();
        let seg = |name: &str| {
            let start = read(&format!(".__{name}_LOAD__")) - 0x4000;
            &bytes[start..start + read(&format!(".__{name}_SIZE__"))]
        };
        let p = stop.prg_snapshot();
        assert_eq!(&p[..seg("RESET").len()], seg("RESET"));
        assert!(p[seg("RESET").len()..256].iter().all(|&b| b == 0));
        let mut want = seg("RUNTIME").to_vec();
        for (operand, dest) in [(rt.entry_operand, 0x8201u16), (rt.nmi_operand, rt.rts_stub)] {
            let i = usize::from(operand - 0x8100);
            assert_eq!(&want[i - 1..i + 2], &[0x20, 0xff, 0xff]);
            want[i..i + 2].copy_from_slice(&dest.to_le_bytes());
        }
        assert_eq!(&p[256..256 + want.len()], want);
        assert!(p[256 + want.len()..512].iter().all(|&b| b == 0));
    }
    fn sample() -> Vec<u8> {
        let mut p = vec![0; 32768];
        p[0x103..0x106].copy_from_slice(&[0x20, 0x00, 0x82]);
        p[0x142..0x145].copy_from_slice(&[0x20, 0x62, 0x81]);
        p[0x161..0x163].copy_from_slice(&[0x40, 0x60]);
        p[0x7ffa..].copy_from_slice(&[0x61, 0x81, 0x00, 0x80, 0x70, 0x81]);
        p
    }
    #[test]
    fn independent_runtime_bounds_vectors_and_patches() {
        let p = sample();
        for end in [0x8201, 0xfffa] {
            assert!(validate_prg(&p, end, 0x8200, 0, RT).is_ok());
        }
        for (end, entry, nmi) in [
            (0x8200, 0x8200, 0),
            (0xfffb, 0x8200, 0),
            (0x8203, 0x81ff, 0),
            (0x8203, 0x8203, 0),
            (0x8203, 0x8200, 0x8203),
        ] {
            assert!(validate_prg(&p, end, entry, nmi, RT).is_err());
        }
        assert!(validate_prg(&p[..32767], 0x8201, 0x8200, 0, RT).is_err());
        for i in [
            0x103, 0x104, 0x105, 0x142, 0x143, 0x144, 0x161, 0x162, 0x201, 0x7ff9, 0x7ffa, 0x7ffb,
            0x7ffc, 0x7ffd, 0x7ffe, 0x7fff,
        ] {
            let mut bad = p.clone();
            bad[i] ^= 1;
            assert!(
                validate_prg(&bad, 0x8201, 0x8200, 0, RT).is_err(),
                "byte {i:04x}"
            );
        }
        for off in [0, 0x8000, 0x8105, 0x81ff, 0xffff] {
            assert!(
                validate_prg(
                    &p,
                    0x8201,
                    0x8200,
                    0,
                    Runtime {
                        entry_operand: off,
                        ..RT
                    }
                )
                .is_err()
            );
        }
        let mut q = p;
        q[0x104] = 2;
        q[0x143..0x145].copy_from_slice(&[1, 0x82]);
        q[0x7ffa] = 0x40;
        assert!(validate_prg(&q, 0x8203, 0x8202, 0x8201, RT).is_ok());
    }
}
