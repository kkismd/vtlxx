//! Private UGK! compiler host. A guest stop is not a validated or published product PRG.
pub mod host;
#[cfg(test)]
mod host_tests;
mod output;
pub mod product;
pub mod source;
use mos6502::{
    Variant,
    cpu::{CPU, WaitState},
    instruction::Nmos6502,
    memory::Bus,
};
use std::{
    io,
    num::NonZeroU64,
    panic::{AssertUnwindSafe, catch_unwind},
};

const START: u16 = 0x4000;
const PRG: u16 = 0x8000;

/// Assembled bytes together with CODE load address, size, and exported entry from the same link.
pub struct Image<'a> {
    bytes: &'a [u8],
}
impl<'a> Image<'a> {
    pub fn from_link(bytes: &'a [u8], labels: &str) -> Result<Self, Fault> {
        fn symbol(labels: &str, name: &str) -> Option<usize> {
            let mut matches =
                labels
                    .lines()
                    .map(str::split_ascii_whitespace)
                    .filter_map(|mut row| {
                        if row.next()? != "al" {
                            return None;
                        }
                        let address = row.next()?;
                        (row.next()? == name).then_some(address)
                    });
            let value = usize::from_str_radix(matches.next()?, 16).ok()?;
            matches.next().is_none().then_some(value)
        }
        if bytes.is_empty()
            || bytes.len() > usize::from(PRG - START)
            || symbol(labels, ".__CODE_LOAD__") != Some(usize::from(START))
            || symbol(labels, ".__CODE_RUN__") != Some(usize::from(START))
            || symbol(labels, ".__CODE_SIZE__") != Some(bytes.len())
            || symbol(labels, ".compiler_entry") != Some(usize::from(START))
        {
            return Err(Fault::Image);
        }
        Ok(Self { bytes })
    }
}

#[derive(Debug, PartialEq, Eq)]
pub enum Fault {
    Image,
    SourceTooLong,
    Overread,
    Transport,
    Read(u16),
    Write(u16),
    MissingFields,
    BadMetadata,
    UnconsumedSource,
    BadStatus(u8),
    OutsideImage(u16),
    BadOpcode(u8),
    Break,
    Halted,
    Core,
    Counter,
    Timeout,
}
#[derive(Debug, PartialEq, Eq)]
pub enum Terminal {
    Generated { user_end: u16, entry: u16, nmi: u16 },
    Diagnostic { code: u8, offset: u16 },
    Internal,
}
/// Inspection only; even a Generated stop has not validated runtime vectors or fixups.
#[derive(Debug)]
pub struct Stop {
    pub terminal: Terminal,
    pub cycles: u64,
    pub pc: u16,
    pub sp: u8,
    pub consumed: usize,
    memory: Box<[u8]>,
}
impl Stop {
    /// Private emulated memory, not an artifact API. Does not perform a CPU bus read.
    pub fn prg_snapshot(&self) -> &[u8] {
        &self.memory[usize::from(PRG)..]
    }
}

struct Session<S> {
    memory: Box<[u8]>,
    source: S,
    len: u16,
    consumed: usize,
    written: u8,
    status: Option<u8>,
    fault: Option<Fault>,
}
impl<S: ExactSizeIterator<Item = io::Result<u8>>> Session<S> {
    fn new(image: &Image<'_>, source: S) -> Result<Self, Fault> {
        let len = u16::try_from(source.len()).map_err(|_| Fault::SourceTooLong)?;
        let mut memory = vec![0; 65536].into_boxed_slice();
        let base = usize::from(START);
        memory[base..base + image.bytes.len()].copy_from_slice(image.bytes);
        Ok(Self {
            memory,
            source,
            len,
            consumed: 0,
            written: 0,
            status: None,
            fault: None,
        })
    }

    fn finish(&self, code: u8) -> Result<Terminal, Fault> {
        let word = |a: usize| u16::from_le_bytes([self.memory[a], self.memory[a + 1]]);
        match code {
            1 => {
                if self.written & 0xfc != 0xfc {
                    return Err(Fault::MissingFields);
                }
                if self.consumed != usize::from(self.len) {
                    return Err(Fault::UnconsumedSource);
                }
                let (user_end, entry, nmi) = (word(0x3f06), word(0x3f08), word(0x3f0a));
                if !(0x8200..=0xfffa).contains(&user_end)
                    || !(0x8200..user_end).contains(&entry)
                    || (nmi != 0 && !(0x8200..user_end).contains(&nmi))
                {
                    return Err(Fault::BadMetadata);
                }
                Ok(Terminal::Generated {
                    user_end,
                    entry,
                    nmi,
                })
            }
            2..=9 | 11 => {
                if self.written & 3 != 3 {
                    return Err(Fault::MissingFields);
                }
                let offset = word(0x3f04);
                if offset > self.len {
                    return Err(Fault::BadMetadata);
                }
                Ok(Terminal::Diagnostic { code, offset })
            }
            10 => Ok(Terminal::Internal),
            _ => Err(Fault::BadStatus(code)),
        }
    }
}
impl<S: ExactSizeIterator<Item = io::Result<u8>>> Bus for Session<S> {
    fn get_byte(&mut self, a: u16) -> u8 {
        if self.fault.is_some() {
            return 0;
        }
        match a {
            0x3f00 => self.len.to_le_bytes()[0],
            0x3f01 => self.len.to_le_bytes()[1],
            0x3f02 if self.consumed == usize::from(self.len) => {
                self.fault = Some(Fault::Overread);
                0
            }
            0x3f02 => match self.source.next() {
                Some(Ok(b)) => {
                    self.consumed += 1;
                    b
                }
                _ => {
                    self.fault = Some(Fault::Transport);
                    0
                }
            },
            0x3f03..=0x3fff => {
                self.fault = Some(Fault::Read(a));
                0
            }
            _ => self.memory[usize::from(a)],
        }
    }
    fn set_byte(&mut self, a: u16, b: u8) {
        if self.fault.is_some() {
            return;
        }
        match a {
            0x3f03 => self.status = Some(b),
            0x3f04..=0x3f0b => {
                self.written |= 1 << (a - 0x3f04);
                self.memory[usize::from(a)] = b;
            }
            0x3f00..=0x3f02 | 0x3f0c..=0x7fff => self.fault = Some(Fault::Write(a)),
            _ => self.memory[usize::from(a)] = b,
        }
    }
}

/// Fixture and future compiler entry. Input is already flattened; no host language parsing.
/// The iterator's exact initial length is the declared transport size; early failure is not EOF.
pub fn run(
    image: &Image<'_>,
    source: impl ExactSizeIterator<Item = io::Result<u8>>,
    max: Option<NonZeroU64>,
) -> Result<Stop, Fault> {
    let mut cpu = CPU::new(Session::new(image, source)?, Nmos6502);
    cpu.registers.program_counter = START; // Not a hardware reset: do not fetch a reset vector.
    loop {
        let pc = cpu.registers.program_counter;
        let index = usize::from(pc)
            .checked_sub(usize::from(START))
            .ok_or(Fault::OutsideImage(pc))?;
        let &op = image.bytes.get(index).ok_or(Fault::OutsideImage(pc))?;
        if op == 0 {
            return Err(Fault::Break);
        }
        // The core also executes undocumented opcodes. Only accept the 151 documented
        // NMOS encodings emitted by ca65 --cpu 6502 (row: high nibble, bit: low nibble).
        const DOCUMENTED: [u16; 16] = [
            0x6763, 0x6363, 0x7773, 0x6363, 0x7763, 0x6363, 0x7763, 0x6363, 0x7572, 0x2773, 0x7777,
            0x7773, 0x7773, 0x6363, 0x7773, 0x6363,
        ];
        if DOCUMENTED[usize::from(op >> 4)] & (1 << (op & 15)) == 0 {
            return Err(
                if matches!(
                    op,
                    0x02 | 0x12
                        | 0x22
                        | 0x32
                        | 0x42
                        | 0x52
                        | 0x62
                        | 0x72
                        | 0x92
                        | 0xb2
                        | 0xd2
                        | 0xf2
                ) {
                    Fault::Halted
                } else {
                    Fault::BadOpcode(op)
                },
            );
        }
        let (_, mode) = Nmos6502::decode(op).ok_or(Fault::BadOpcode(op))?;
        if index + usize::from(mode.extra_bytes()) >= image.bytes.len() {
            return Err(Fault::OutsideImage(pc));
        }
        let before = cpu.cycles;
        let step = catch_unwind(AssertUnwindSafe(|| cpu.single_step()));
        if let Some(e) = cpu.memory.fault.take() {
            return Err(e);
        }
        if !step.map_err(|_| Fault::Core)? {
            return Err(Fault::BadOpcode(op));
        }
        if cpu.wait_state() != WaitState::Running {
            return Err(Fault::Halted);
        }
        if cpu.cycles <= before {
            return Err(Fault::Counter);
        }
        if max.is_some_and(|n| cpu.cycles > n.get()) {
            return Err(Fault::Timeout);
        }
        if let Some(code) = cpu.memory.status {
            return Ok(Stop {
                terminal: cpu.memory.finish(code)?,
                cycles: cpu.cycles,
                pc: cpu.registers.program_counter,
                sp: cpu.registers.stack_pointer.0,
                consumed: cpu.memory.consumed,
                memory: cpu.memory.memory,
            });
        }
        if max.is_some_and(|n| cpu.cycles == n.get()) {
            return Err(Fault::Timeout);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn transport_fault_latches_and_discards_later_bus_writes() {
        let image = Image { bytes: &[0xea] };
        let mut bus = Session::new(
            &image,
            [Err(io::Error::other("fault")), Ok(0xff)].into_iter(),
        )
        .unwrap();
        bus.get_byte(0x3f02); // the Bus API cannot return Result
        bus.set_byte(0x8000, 0xac);
        bus.set_byte(0x3f04, 1);
        bus.set_byte(0x3f03, 10);
        bus.get_byte(0x3f02); // must not consume the second item
        assert_eq!(
            (
                bus.fault,
                bus.status,
                bus.consumed,
                bus.written,
                bus.memory[0x8000],
                bus.source.len()
            ),
            (Some(Fault::Transport), None, 0, 0, 0, 1)
        );
    }

    #[test]
    fn absolute_port_trace_is_once_per_instruction() {
        struct Trace<B>(B, Vec<(char, u16)>);
        impl<B: Bus> Bus for Trace<B> {
            fn get_byte(&mut self, a: u16) -> u8 {
                if (0x3f00..0x4000).contains(&a) {
                    self.1.push(('r', a));
                }
                self.0.get_byte(a)
            }
            fn set_byte(&mut self, a: u16, b: u8) {
                if (0x3f00..0x4000).contains(&a) {
                    self.1.push(('w', a));
                }
                self.0.set_byte(a, b);
            }
        }
        // LDA abs (length lo/hi and source byte), STA abs (output and terminal).
        let bytes = [
            0xad, 0, 0x3f, 0xad, 1, 0x3f, 0xad, 2, 0x3f, 0x8d, 4, 0x3f, 0x8d, 3, 0x3f,
        ];
        let image = Image { bytes: &bytes };
        let bus = Session::new(&image, [Ok(10)].into_iter()).unwrap();
        let mut cpu = CPU::new(Trace(bus, Vec::new()), Nmos6502);
        cpu.registers.program_counter = START;
        for _ in 0..5 {
            assert!(cpu.single_step());
        }
        assert_eq!(
            cpu.memory.1,
            [
                ('r', 0x3f00),
                ('r', 0x3f01),
                ('r', 0x3f02),
                ('w', 0x3f04),
                ('w', 0x3f03)
            ]
        );
        assert_eq!(cpu.cycles, 20);
        assert_eq!((cpu.memory.0.consumed, cpu.memory.0.status), (1, Some(10)));
    }
}
