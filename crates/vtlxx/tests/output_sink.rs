use std::{
    cell::RefCell,
    io::{self, Write},
    rc::Rc,
};
use vtlxx::{Machine, RuntimeError, SourceError};

struct Sink(Rc<RefCell<Vec<u8>>>);
impl Write for Sink {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if !self.0.borrow().is_empty() {
            return Err(io::ErrorKind::BrokenPipe.into());
        }
        self.0.borrow_mut().push(bytes[0]);
        Ok(1)
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}

#[test]
fn output_failure_stops_source_and_preserves_external_prefix() {
    let bytes = Rc::new(RefCell::new(Vec::new()));
    let mut machine = Machine::new();
    machine.set_output(Sink(bytes.clone()));
    assert_eq!(
        machine.execute_source("?=123 A=7").map(|_| ()),
        Err(SourceError::Runtime(RuntimeError::OutputError))
    );
    assert_eq!(&*bytes.borrow(), b"1");
}
