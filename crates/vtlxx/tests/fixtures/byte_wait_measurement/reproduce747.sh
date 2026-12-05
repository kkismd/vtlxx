#!/bin/bash
set -eu
ROOT=$(pwd)
OUT=${1:-/tmp/vtl747-reproduce}
mkdir -p "$OUT/tool" "$OUT/runner/src"
for f in cycles.py cycles.rs product_sizes.py; do git show 8fb6cb91abf826293d46043c5f0c1f64c3ef0f0e:docs/research/byte-direct-frontend/$f > "$OUT/tool/$f"; done
cat > "$OUT/746.patch" <<'PATCH746'
--- cycles.rs
+++ cycles.rs
@@ -32,12 +32,16 @@
     let mut phase_start = [None; 5];
     let mut phase_min = [u8::MAX; 5];
     phase_start[0] = Some(cpu.registers.stack_pointer.0);
+    let n: usize = args[3].rsplit('/').next().unwrap().chars().filter(char::is_ascii_digit).collect::<String>().parse().unwrap();
+    let hybrid = args[3].rsplit('/').next().unwrap().starts_with('h');
+    let mut accesses = Vec::new();
+    let mut observing = false;
     let mut active = None;
     let mut procedure_cycles = Vec::new();
     loop {
         let pc = cpu.registers.program_counter;
         phase_min[phase] = phase_min[phase].min(cpu.registers.stack_pointer.0);
-        let procedure = labels[".cc_arena"] + 1;
+        let procedure = labels[".cc_arena"] + if hybrid { 8 } else { 1 };
         if pc == procedure {
             assert!(active.is_none());
             active = Some((cpu.cycles, cpu.registers.stack_pointer.0));
@@ -49,6 +53,11 @@
                     phase = index + 1;
                     phase_start[phase] = Some(cpu.registers.stack_pointer.0);
                 }
+                if index == 2 {
+                    for i in 0..n { cpu.memory.set_byte(0xa000 + i as u16, (i+1) as u8); }
+                    observing = true;
+                }
+                if index == 3 { observing = false; }
                 if index == 1 {
                     let pointer = labels[".cc_cursor"];
                     let end = u16::from_le_bytes([cpu.memory.get_byte(pointer), cpu.memory.get_byte(pointer + 1)]);
@@ -84,6 +93,19 @@
             let high = cpu.memory.get_byte(cpu.registers.stack_pointer.to_u16());
             cpu.registers.program_counter = u16::from_le_bytes([low, high]).wrapping_add(1);
         } else {
+            if observing {
+                let op = cpu.memory.get_byte(pc);
+                let lo = cpu.memory.get_byte(pc.wrapping_add(1));
+                let addr = match op {
+                    0xad | 0x8d => Some(u16::from_le_bytes([lo, cpu.memory.get_byte(pc.wrapping_add(2))])),
+                    0xb1 | 0x91 => Some(u16::from_le_bytes([cpu.memory.get_byte(lo as u16), cpu.memory.get_byte(lo.wrapping_add(1) as u16)]).wrapping_add(cpu.registers.index_y as u16)),
+                    _ => None,
+                };
+                if let Some(a) = addr {
+                    if (0xa000..0xa000+n as u16).contains(&a) && matches!(op,0xad|0xb1) { accesses.push(('R',a,cpu.memory.get_byte(a))); }
+                    if a == 0xf000 && matches!(op,0x8d|0x91) { accesses.push(('W',a,cpu.registers.accumulator)); }
+                }
+            }
             let returning = active.is_some_and(|(_, sp)| {
                 cpu.registers.stack_pointer.0 == sp && cpu.memory.get_byte(pc) == 0x60
             });
@@ -94,6 +116,9 @@
             }
         }
     }
+    let expected: Vec<_> = (0..n).flat_map(|i| [('R',0xa000+i as u16,(i+1) as u8),('W',0xf000,(i+1) as u8)]).collect();
+    assert_eq!(accesses,expected,"logical access sequence");
+    println!("{} verified {} alternating logical reads/writes",args[3], n);
     let t = times.map(|time| time.expect("missing phase marker"));
     assert_eq!(output, args[4].as_bytes(), "fixture output");
     assert!(!procedure_cycles.is_empty(), "no procedure calls observed");
PATCH746
cat > "$OUT/747.patch" <<'PATCH747'
--- cycles-746.rs
+++ cycles-747.rs
@@ -32,8 +32,12 @@
     let mut phase_start = [None; 5];
     let mut phase_min = [u8::MAX; 5];
     phase_start[0] = Some(cpu.registers.stack_pointer.0);
-    let n: usize = args[3].rsplit('/').next().unwrap().chars().filter(char::is_ascii_digit).collect::<String>().parse().unwrap();
-    let hybrid = args[3].rsplit('/').next().unwrap().starts_with('h');
+    let n: usize = 1;
+    let ready_at: usize = args[4].parse().unwrap();
+    let poll = args[3].contains("poll");
+    let mut reads = 0usize;
+    let hybrid = args[3].contains("a1");
+    let snap = args[3].contains("snap");
     let mut accesses = Vec::new();
     let mut observing = false;
     let mut active = None;
@@ -41,7 +45,7 @@
     loop {
         let pc = cpu.registers.program_counter;
         phase_min[phase] = phase_min[phase].min(cpu.registers.stack_pointer.0);
-        let procedure = labels[".cc_arena"] + if hybrid { 8 } else { 1 };
+        let procedure = labels[".cc_arena"] + if args[3].contains("ppu") { 28 } else if args[3].contains("invert") { 27 } else if args[3].contains("fixed") { 25 } else if snap { 12 } else if hybrid { 14 } else { 1 };
         if pc == procedure {
             assert!(active.is_none());
             active = Some((cpu.cycles, cpu.registers.stack_pointer.0));
@@ -54,10 +58,11 @@
                     phase_start[phase] = Some(cpu.registers.stack_pointer.0);
                 }
                 if index == 2 {
-                    for i in 0..n { cpu.memory.set_byte(0xa000 + i as u16, (i+1) as u8); }
+                    for i in 0..n { cpu.memory.set_byte(0xa000 + i as u16, if poll { 0 } else { ready_at as u8 }); }
+                    cpu.memory.set_byte(0xa001, 42);
                     observing = true;
                 }
-                if index == 3 { observing = false; }
+                if index == 3 { observing = false; if args[3].contains("fixed") || args[3].contains("invert") { assert_eq!(cpu.memory.get_byte(0x2b), 42); assert_eq!(cpu.memory.get_byte(0x2c), 0); } }
                 if index == 1 {
                     let pointer = labels[".cc_cursor"];
                     let end = u16::from_le_bytes([cpu.memory.get_byte(pointer), cpu.memory.get_byte(pointer + 1)]);
@@ -102,8 +107,9 @@
                     _ => None,
                 };
                 if let Some(a) = addr {
-                    if (0xa000..0xa000+n as u16).contains(&a) && matches!(op,0xad|0xb1) { accesses.push(('R',a,cpu.memory.get_byte(a))); }
-                    if a == 0xf000 && matches!(op,0x8d|0x91) { accesses.push(('W',a,cpu.registers.accumulator)); }
+                    if a == 0xa000 && matches!(op,0xad|0xb1) && poll { reads += 1; cpu.memory.set_byte(a, if reads >= ready_at { if args[3].contains("ppu") { 64 } else { 128 } } else { 0 }); }
+                    if (0xa000..=0xa001).contains(&a) && matches!(op,0xad|0xb1) { accesses.push(('R',a,cpu.memory.get_byte(a),cpu.cycles)); }
+                    if (a == 0xf000 || (0xa002..=0xa003).contains(&a)) && matches!(op,0x8d|0x91) { accesses.push(('W',a,cpu.registers.accumulator,cpu.cycles)); }
                 }
             }
             let returning = active.is_some_and(|(_, sp)| {
@@ -116,11 +122,10 @@
             }
         }
     }
-    let expected: Vec<_> = (0..n).flat_map(|i| [('R',0xa000+i as u16,(i+1) as u8),('W',0xf000,(i+1) as u8)]).collect();
-    assert_eq!(accesses,expected,"logical access sequence");
-    println!("{} verified {} alternating logical reads/writes",args[3], n);
+    if poll { let expected_status = if args[3].contains("twice") { ready_at + 1 } else { ready_at }; assert_eq!(accesses.len(), expected_status + if args[3].contains("twice") || args[3].contains("ppu") { 2 } else { 1 }); assert_eq!(accesses.iter().filter(|v| v.1 == 0xa000).count(), expected_status); if args[3].contains("ppu") { assert_eq!(accesses.iter().filter(|v| v.1 == 0xa002).count(), 2); assert_eq!((accesses[reads].0, accesses[reads].1, accesses[reads].2), ('W', 0xa002, 1)); assert_eq!((accesses[reads+1].0, accesses[reads+1].1, accesses[reads+1].2), ('W', 0xa002, 2)); } else { assert_eq!(accesses.iter().filter(|v| v.1 == 0xa001).count(), if args[3].contains("twice") { 2 } else { 1 }); assert_eq!(accesses.last().unwrap().1, 0xa001); } }
+    println!("accesses={accesses:?}");
     let t = times.map(|time| time.expect("missing phase marker"));
-    assert_eq!(output, args[4].as_bytes(), "fixture output");
+
     assert!(!procedure_cycles.is_empty(), "no procedure calls observed");
     let starts = phase_start.map(|value| value.expect("missing phase entry"));
     println!("{} source={} startup={} compile={} setup={} runtime={} return={} total={} procedure_including_rts={:?} including_jsr={:?} output={:?}",
PATCH747
cp "$OUT/tool/cycles.rs" "$OUT/runner/src/main.rs"
patch "$OUT/runner/src/main.rs" "$OUT/746.patch"
patch "$OUT/runner/src/main.rs" "$OUT/747.patch"
python3 - "$OUT/runner/src/main.rs" <<'PYRUNNER'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text().replace('if index == 3 { observing = false;', 'if index == 3 { observing = false; if args[3].contains("ppu") { assert_eq!(cpu.memory.get_byte(0x29), 0); assert_eq!(cpu.memory.get_byte(0x2a), 0); }')
p.write_text(s)
PYRUNNER
printf '[package]\nname="vtl747"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nmos6502="=0.10.1"\n' > "$OUT/runner/Cargo.toml"
export VTL747_ROOT="$ROOT" VTL747_OUT="$OUT"
(cd "$OUT/tool" && python3 -c 'import os, cycles, product_sizes; from pathlib import Path; cycles.ROOT = product_sizes.ROOT = Path(os.environ["VTL747_ROOT"]); cycles.instrument(Path(os.environ["VTL747_OUT"])/"raw", None)')
cargo build --offline --manifest-path "$OUT/runner/Cargo.toml"
printf '%s' '&=q8 [ A=:($A000)&$80 ] &=d8 [ B=:($A001) ] &=p [ q=() *=A==0 [ q=() ] d=() ] p=()' > "$OUT/poll_fixed.vtl"
printf '%s' '&=q8 [ A=:($A000)&$80 ] &=d8 [ B=:($A001) ] &=p [ A=0 *=A==0 [ q=() ] d=() ] p=()' > "$OUT/poll_fixedinit.vtl"
printf '%s' '&=q8 [ A=:($A000)&$80 ] &=p [ q=() *=A==0 [ q=() ] B=:($A001) ] p=()' > "$OUT/poll_a1simple.vtl"
printf '%s' '&=q8 [ A=:($A000)&$80^$80 ] &=d8 [ B=:($A001) ] &=p [ q=() *=A [ q=() ] d=() ] p=()' > "$OUT/poll_invert.vtl"
printf '%s' '&=q8 [ A=:($A000)&$80^$80 ] &=d8 [ B=:($A001) ] &=p [ q=() *=A [ q=() ] d=() ] p=() p=()' > "$OUT/poll_invert_twice.vtl"
printf '%s' '&=q8 [ A=:($A000)&$40^$40 ] &=d8 [ :=$A002,1 :=$A002,2 ] &=p [ q=() *=A [ q=() ] d=() ] p=()' > "$OUT/poll_ppu.vtl"
for name in poll_fixed poll_fixedinit poll_a1simple poll_invert poll_ppu; do
  for n in 1 2 4; do "$OUT/runner/target/debug/vtl747" "$OUT/raw/probe.bin" "$OUT/raw/probe.lbl" "$OUT/$name.vtl" "$n"; done
done
"$OUT/runner/target/debug/vtl747" "$OUT/raw/probe.bin" "$OUT/raw/probe.lbl" "$OUT/poll_invert_twice.vtl" 1

# Set VTL752_INTEGRATED=1 only when ROOT contains the experimental frontend.
if [ "${VTL752_INTEGRATED:-0}" = 1 ]; then
  python3 - "$OUT/runner/src/main.rs" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text().replace('if args[3].contains("ppu") { 28 }', 'if args[3].contains("newppu") { 1 } else if args[3].contains("ppu") { 28 }')
s = s.replace('if pc == procedure {\n            assert!(active.is_none());', 'if pc == procedure && active.is_none() {')
p.write_text(s)
PY
  cargo build --offline --manifest-path "$OUT/runner/Cargo.toml"
  printf '%s' '&=p8 [ *=$A000,$40,1 ~=~&0 A=~ :=$A002,1 :=$A002,2 ] p=()' > "$OUT/poll_newppu.vtl"
  for n in 1 2 4; do "$OUT/runner/target/debug/vtl747" "$OUT/raw/probe.bin" "$OUT/raw/probe.lbl" "$OUT/poll_newppu.vtl" "$n"; done
fi
