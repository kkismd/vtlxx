"""Opt-in: exercise the product CLI and packaged UG04 ROM, not a patched PRG."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import re

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples" / "ug04.ugk"
TILES = SAMPLE.with_suffix(".chrtxt")
CHECK = Path(__file__).with_name("ug04.lua")

# Independent plane bytes; index 0 and the unmentioned remainder stay blank.
TILE = [
    bytes.fromhex("A0 C0 A0 80 80 84 82 FF 60 00 00 10 08 04 02 00"),
    bytes.fromhex("00 00 00 08 10 20 40 00 01 03 05 09 11 01 01 FF"),
    bytes.fromhex("20 30 F8 BC BE BC 30 20 20 30 38 7C 7E 7C 30 20"),
]

def compile_file(cli, source, fmt, dest):
    cmd = [cli, "compile", source, "--format", fmt, "-o", dest]
    if fmt == "nes":
        cmd += ["--chr-text", TILES]
    subprocess.run(cmd, check=True, timeout=120)

def expected_chr():
    return bytes(16) + b"".join(TILE) + bytes(8192 - 64)

def execute(agent, rom, out, frames, inputs=None, reset=False):
    out.mkdir()
    (out / "home").mkdir()
    script = out / "observe.lua"
    script.write_text(CHECK.read_text().replace("__RESET_RUN__", "true" if reset else "false"))
    cmd = [agent, rom, "--home", out / "home", "--frames", str(frames),
           "--lua", script, "--lua-timeout", "3", "--timeout", "25",
           "--screenshot", out / "screen.png"]
    if inputs:
        cmd += ["--input", inputs]
    p = subprocess.run(cmd, cwd=out, env=dict(os.environ, DISPLAY="", WAYLAND_DISPLAY=""),
                       capture_output=True, timeout=35)
    (out / "stdout.jsonl").write_bytes(p.stdout)
    (out / "stderr.log").write_bytes(p.stderr)
    events = [json.loads(x) for x in p.stdout.splitlines() if x.strip()]
    logs = [x for x in events if x.get("event") == "lua_log"]
    assert len(logs)==1, (out,events[-1:])
    return p.returncode, logs[0], events[-1]

def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument("cli", type=Path)
    p.add_argument("agent", type=Path)
    p.add_argument("out", type=Path, help="new directory for ROM, traces and screenshots")
    a = p.parse_args()
    cli, agent, out = a.cli.resolve(), a.agent.resolve(), a.out.resolve()
    out.mkdir()
    prg, rom = out / "ug04.prg", out / "ug04.nes"
    compile_file(cli, SAMPLE, "prg", prg)
    compile_file(cli, SAMPLE, "nes", rom)
    image = rom.read_bytes()
    assert len(image) == 40976
    assert image[:16] == bytes.fromhex("4E45531A020101080000000000000000")
    assert image[16:32784] == prg.read_bytes()
    assert image[32784:] == expected_chr()


    def success(name, frames, inputs=None, reset=False):
        folder = out / name
        rc, log, summary = execute(agent, rom, folder, frames, inputs, reset)
        assert rc == 0 and summary.get("ok") is True and log["error_count"] == 0, (name, log)
        if not reset:
            assert (summary["reason"], summary["frames_executed"]) == ("frame_limit", frames)
        assert "BOOT " in log["text"] and "NOTIFY " in log["text"]
        return log["text"]

    def notifies(log):
        return [(int(i), int(v)) for i, v in re.findall(r"^NOTIFY (\d+) (\d+) ", log, re.M)]

    config = "0:a,right@4-7"
    for name, frames in [("initial", 4), ("held", 6), ("published", 7)]:
        log = success(name, frames, config)
        assert notifies(log) == [(i,129) for i in range(1,frames-2)]
        verify_screen(out/name/"screen.png", new=(name=="published"), right=True)
    for label, buttons, code in [("none",None,0), ("a","a",128),
                                  ("right","right",1), ("both","a,right",129)]:
        spec = f"0:{buttons}@4-7" if buttons else None
        log = success(label, 11, spec)
        assert notifies(log) == [(i,code if i<=4 else 0) for i in range(1,9)]
        active = re.findall(r"^APU (.*)$",log,re.M)
        tone = ["4015 01","4000 BA","4001 00","4002 FD","4003 08"]
        assert active == (tone if code & 128 else []) + ["4015 00"]*2, "APU tone sequence"
        assert len(re.findall(r"^RTI ",log,re.M))==8
        verify_screen(out/label/"screen.png", new=True, right=False)
    restart = success("restart",19,"0:start@5-5",True)
    before, after = restart.split("RESTART ")
    for section in (before,after):
        assert all(x in section for x in ["BOOT ","STOP ","HALT "]) and notifies(section)==[(1,0),(2,16)]
    source = SAMPLE.read_text()
    for name,old,new,diag in [
        ("early","phase = 1;","phase = 1; ready = 1;","early publication"),
        ("dma","if ready == 1 {","if ready == 0 { dma = 2; } if ready == 1 {","DMA on unpublished payload"),
        ("serial","X = 8;","X = 7;","eight pad reads"),
    ]:
        assert source.count(old)==1
        src = out / (name+".ugk")
        src.write_text(source.replace(old,new))
        bad = src.with_suffix(".nes")
        compile_file(cli,src,"nes",bad)
        rc,log,summary = execute(agent,bad,out/(name+"-negative"),8,config)
        assert rc!=0 and summary["reason"]=="lua_error" and diag in log["text"], (name,log)
    print("UG04: eight runs; initial/held/published frames, four pad paths, restart and three negative controls passed.")

def verify_screen(path, new, right):
    # Fixed Mesen default NTSC palette, not RGB promised by the cartridge.
    bg = ["000000","b53120","ea9e22","fffeff"]
    sp = ["000000","388700","88d800","fffeff"]
    expected = bytearray(256*240*3)
    def draw(index, x, y, colors):
        t = TILE[index-1]
        for row in range(8):
            for col in range(8):
                mask=128>>col
                v=bool(t[row]&mask) + 2*bool(t[8+row]&mask)
                off=3*((y+row)*256+x+col)
                expected[off:off+3]=bytes.fromhex(colors[v])
    draw(2 if new else 1,96,96,bg)
    draw(1 if new else 2,104,96,bg)
    draw(3,(144 if right else 120) if new else 96,120 if new else 112,sp)
    actual=subprocess.run(["ffmpeg","-v","error","-i",path,"-f","rawvideo",
                           "-pix_fmt","rgb24","-"],check=True,capture_output=True,timeout=15).stdout
    assert actual==expected, f"unexpected full frame: {path}"

if __name__ == "__main__":
    main()
