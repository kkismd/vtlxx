"""Build and verify the NES sound example, including the recorded PCM waveform."""
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import wave

from nes_runner import RunFailure, execute, run

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "nes"
CHECK = Path(__file__).resolve().parents[1] / "fixtures" / "nes" / "sound_check.lua"
MARKER = "VTLXX_NES_SOUND_COMPLETE"
CPU_HZ = 1_789_773
FRAME_RATE = CPU_HZ * 3 / (341 * 262)


def read_pcm(path):
    with wave.open(str(path), "rb") as audio:
        params = audio.getparams()
        assert (params.nchannels, params.sampwidth, params.framerate, params.comptype) == (2, 2, 48000, "NONE"), \
            f"unexpected WAV format: {params}"
        raw = audio.readframes(params.nframes)
    values = struct.unpack("<" + "h" * (len(raw) // 2), raw)
    mono = [(values[i] + values[i + 1]) / 2.0 for i in range(0, len(values), 2)]
    return params.framerate, mono


def window_stats(samples, rate, start_frame, enable_frame, offset, duration=3.0):
    # PCM begins with the first emulated frame. The enable write is observed in
    # Lua's PPU frame counter; discard two complete frames after each update so
    # the analysis avoids register-write and analog-filter transients.
    start = round((enable_frame - start_frame + offset) * rate / FRAME_RATE)
    end = round(start + duration * rate / FRAME_RATE)
    assert 0 <= start < end <= len(samples), f"audio window {start}..{end} is outside {len(samples)} samples"
    values = samples[start:end]
    mean = sum(values) / len(values)
    ac = [value - mean for value in values]
    rms = math.sqrt(sum(value * value for value in ac) / len(ac))
    crossings = []
    for i in range(1, len(ac)):
        if ac[i - 1] <= 0 < ac[i]:
            fraction = -ac[i - 1] / (ac[i] - ac[i - 1])
            crossings.append(i - 1 + fraction)
    frequency = None if len(crossings) < 3 else (len(crossings) - 1) * rate / (crossings[-1] - crossings[0])
    return rms, frequency


def main():
    if len(sys.argv) != 2:
        raise RuntimeError("expected Cargo-selected vtlxx6502 executable")
    agent = os.environ.get("MESEN_AGENT")
    if not agent:
        raise RuntimeError("MESEN_AGENT must name the pinned v0.1.0 executable")

    root = Path(tempfile.mkdtemp(prefix="vtlxx-nes-sound-"))
    rom = root / "sound.nes"
    wav_path = root / "sound.wav"
    status = execute([sys.argv[1], str(EXAMPLE / "sound.vtl"), "-o", str(rom)], root, 60)
    if status != 0:
        raise RunFailure("build", f"CLI exited {status}", root)

    data = rom.read_bytes()
    assert len(data) == 40976, f"unexpected ROM size: {len(data)}"
    assert data[:16] == b"NES\x1a\x02\x01\x00\x00" + bytes(8), "expected mapper 0, NROM-256, horizontal mirroring"
    assert data[16 + 32768:] == (EXAMPLE / "static.chr").read_bytes(), "ROM CHR differs from shared static asset"

    output = run(Path(agent).resolve(), rom, CHECK, 150, marker=MARKER, audio=wav_path, timeout=60)
    events = [json.loads(line) for line in (output / "stdout.jsonl").read_text(encoding="utf-8").splitlines()]
    log = next(event["text"] for event in events if event.get("event") == "lua_log")
    match = re.search(r"sound enabled frame=(\d+) expected_updates=(\d+)\.\.(\d+)", log)
    verified = re.search(r"sound verified fixed frame window=(\d+)\.\.(\d+)", log)
    summary = next(event for event in events if event["event"] == "summary")
    assert match and verified, f"missing enable-anchored audio register evidence: {log}"
    enable_frame, first, last = map(int, match.groups())
    assert (first, last) == (enable_frame + 1, enable_frame + 64), "register window is not anchored to NMI enable"
    assert tuple(map(int, verified.groups())) == (first, last), "Lua did not verify the complete 64-frame window"
    assert summary["start_frame"] == 1 and summary["frames_executed"] == 150, f"unexpected run frame summary: {summary}"

    rate, samples = read_pcm(wav_path)
    duration = len(samples) / rate
    expected_duration = summary["frames_executed"] / FRAME_RATE
    assert abs(duration - expected_duration) <= 1.0 / FRAME_RATE, \
        f"WAV duration {duration:.4f}s does not map to {summary['frames_executed']} emulated frames"

    tone_a, tone_b, silence_a, silence_b = [], [], [], []
    for cycle in range(2):
        base = cycle * 32
        tone_a.append(window_stats(samples, rate, summary["start_frame"], enable_frame, base + 3.0))
        silence_a.append(window_stats(samples, rate, summary["start_frame"], enable_frame, base + 11.0))
        tone_b.append(window_stats(samples, rate, summary["start_frame"], enable_frame, base + 19.0))
        silence_b.append(window_stats(samples, rate, summary["start_frame"], enable_frame, base + 27.0))

    def check_tone(name, observations, expected_hz):
        for index, (rms, frequency) in enumerate(observations):
            assert rms > 100, f"{name} cycle {index + 1} is silent (AC RMS {rms:.1f})"
            assert frequency is not None and abs(frequency - expected_hz) <= expected_hz * 0.02, \
                f"{name} cycle {index + 1} fundamental {frequency} Hz, expected {expected_hz:.1f} Hz ±2%"

    check_tone("timer $EF", tone_a, CPU_HZ / (16 * (0xEF + 1)))
    check_tone("timer $FF", tone_b, CPU_HZ / (16 * (0xFF + 1)))
    loudest = max(rms for rms, _ in tone_a + tone_b)
    quietest = max(rms for rms, _ in silence_a + silence_b)
    assert quietest < loudest * 0.10, f"silence AC RMS {quietest:.1f} is not below 10% of tone RMS {loudest:.1f}"
    assert all(freq is not None for _, freq in tone_a + tone_b), "recording is DC or lacks periodic pulse crossings"

    print(f"sound: enable frame {enable_frame}; PCM {rate} Hz stereo/16-bit, {duration:.3f}s; "
          f"$EF {tone_a[0][1]:.1f} Hz, $FF {tone_b[0][1]:.1f} Hz, silence/tone AC RMS "
          f"{quietest:.1f}/{loudest:.1f}; two 32-frame cycles verified; WAV {wav_path}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (AssertionError, OSError, RunFailure, subprocess.SubprocessError, wave.Error) as error:
        print(error, file=sys.stderr, flush=True)
        raise SystemExit(1)
