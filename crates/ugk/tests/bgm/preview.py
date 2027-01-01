"""Create a two-loop listening excerpt from real Mesen WAV; no synthesized audio."""

import wave, sys
import numpy as np
from pathlib import Path

src, out = map(Path, sys.argv[1:3])
with wave.open(str(src), "rb") as w:
    ch = w.getnchannels()
    fs = w.getframerate()
    assert ch == 2 and fs == 48000 and w.getsampwidth() == 2
    a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, ch)
start = int(np.flatnonzero(np.max(abs(a.astype(float)), axis=1) > 100)[0])
samples = round(2 * 390 * 29780.5 / 1789773 * fs)
seg = a[start : start + samples].astype(float)
assert len(seg) == samples
gain = 10 ** (12 / 20)
seg *= gain
# Fade endpoints only, for a click-free standalone preview, never the test recording.
seg[:96] *= np.linspace(0, 1, 96)[:, None]
seg[-480:] *= np.linspace(1, 0, 480)[:, None]
assert np.max(abs(seg)) < 32767
with wave.open(str(out), "wb") as w:
    w.setparams((ch, 2, fs, 0, "NONE", "not compressed"))
    w.writeframes(np.round(seg).astype("<i2").tobytes())
print(
    "input start (sample frames):",
    start,
    "length (sample frames):",
    samples,
    "peak:",
    np.max(abs(seg)),
)
