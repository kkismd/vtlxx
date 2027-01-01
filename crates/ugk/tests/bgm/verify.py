"""Independent musical and bus oracle. Sequences are cumulative score, not the driver's state machine."""

from pathlib import Path
import os, json, wave
import numpy as np

D = Path(os.environ.get("OUT", "out")).resolve()
from oracle import demo, fixture, expected


def check(name):
    score = fixture if name == "boundary" else demo
    counts = []
    buckets = {}
    prev = None
    starts = stops = halts = resets = 0
    n = 0
    outwrites = []
    sp = set()
    for l in (D / name / "bus.txt").read_text().splitlines():
        if l.startswith("START"):
            starts += 1
            assert outwrites[-3:] == ["4000:b0", "4001:08", "4015:01"]
            assert outwrites[:-3] == ["4017:40", "4010:00", "4015:00"]
            outwrites.clear()
            counts.append(0)
            prev = None
        elif l.startswith("W "):
            outwrites.append(l.split()[2])
        elif l.startswith("STOP"):
            assert not outwrites
            stops += 1
        elif l.startswith("HALT"):
            assert outwrites == ["4010:00", "4015:00", "4017:40"]
            halts += 1
            outwrites.clear()
        elif l.startswith("RESET"):
            resets += 1
            assert not outwrites
        elif l.startswith("T "):
            s = l.split()
            _, n, vector, tick, tc, vc, ss = s[:7]
            n, vector, tick, tc, vc, ss = map(int, (n, vector, tick, tc, vc, ss))
            counts[-1] += 1
            assert counts[-1] == n
            cls, want = expected(score, n)
            actual = s[7] if len(s) > 7 else ""
            assert actual == want, (name, n, cls, want, actual)
            if prev is not None:
                assert 29770 <= vector - prev <= 29790
            prev = vector
            buckets.setdefault(cls, set()).add((tc, vc))
            sp.add(255 - ss)
    assert not outwrites, (name, outwrites)
    if name in ("demo", "busy", "boundary"):
        assert (
            starts == 1
            and stops == 0
            and counts == [{"demo": 788, "busy": 790, "boundary": 922}[name]]
        )
    if name == "resets":
        assert resets == 2 and starts == 3 and counts == [6, 38, 70]
    if name.startswith("finite"):
        assert (
            starts == stops == halts
            and counts == [34] * starts
            and starts == (2 if name == "finite_reset" else 1)
        )
    return dict(
        ticks_per_epoch=counts,
        reset=resets,
        stop=stops,
        tick_and_nmi_cycles={k: sorted(v) for k, v in buckets.items()},
        stack_bytes=sorted(sp),
    )


def pcm(name):
    w = wave.open(str(D / name / "capture.wav"), "rb")
    fs = w.getframerate()
    assert (fs, w.getsampwidth(), w.getnchannels()) == (48000, 2, 2)
    a = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2)
    assert np.array_equal(a[:, 0], a[:, 1])
    return a[:, 0].astype(float), fs


def audio():
    a, fs = pcm(
        "boundary"
    )  # recording starts before first NMI. Signal onset independently detected.
    start = int(np.flatnonzero(abs(a) > 100)[0])
    samples_per_frame = fs * 29780.5 / 1789773

    def region(n0, n1):
        return a[start + round(n0 * samples_per_frame) : start + round(n1 * samples_per_frame)]

    def freq(region):
        N = len(region)
        k = (
            np.argmax(abs(np.fft.rfft((region - np.mean(region)) * np.hanning(N), n=1 << 19))[100:])
            + 100
        )
        return k * fs / (1 << 19)

    freqs = []
    for n0, n1, p in [(8, 250, 510), (290, 342, 254), (369, 450, 126)]:
        got = freq(region(n0, n1))
        expected_hz = 1789773 / (16 * (p + 1))
        assert abs(got - expected_hz) < 0.05, (got, expected_hz)
        freqs.append([p, round(expected_hz, 3), round(got, 3)])
    rests = []
    for l, h in [(258, 283), (349, 363)]:
        peak = float(np.max(abs(region(l, h))))
        assert peak <= 2, peak
        rests.append(peak)
    # Locate real audio edges in 1ms windows; retrigger at tick2 is identified by the bus.
    blocks = np.sqrt(np.mean(a[: len(a) // 48 * 48].reshape(-1, 48) ** 2, axis=1))
    edges = []
    for n, is_on in [(256, False), (286, True), (346, False), (366, True)]:
        ms = (start + n * samples_per_frame) / 48
        candidates = [
            j
            for j in range(int(ms) - 20, int(ms) + 22)
            if (blocks[j] > 70) == is_on and (blocks[j - 1] > 70) != is_on
        ]
        assert candidates, (n, ms)
        err = min(candidates, key=lambda x: abs(x - ms)) - ms
        assert -3 <= err <= (3 if is_on else 18), (n, err)
        edges.append([n, round(err, 2)])
    # Check every sounded demo event in two loops. Exclude note boundaries and
    # remove DC; zero-pad the Hann-windowed spectrum to resolve short events.
    notes, _ = pcm("demo")
    onset = int(np.flatnonzero(abs(notes) > 100)[0])
    at = 0
    errors = []
    for timer, frames in demo * 2:
        if timer is not None:
            lower = onset + round((at + 1) * samples_per_frame)
            upper = onset + round((at + frames - 1) * samples_per_frame)
            clip = notes[lower:upper]
            wanted = 1789773 / (16 * (timer + 1))
            measured = freq(clip)
            errors.append(abs(measured - wanted))
        at += frames
    assert len(errors) == 52 and max(errors) < 0.36, max(errors)
    b, _ = pcm("finite")
    assert np.max(abs(b[-fs // 2 :])) == 0
    return dict(
        demo_sounded_events=len(errors),
        demo_max_error_hz=max(errors),
        capture_rate=fs,
        start_sample=start,
        test_note_period_expected_measured_Hz=freqs,
        stable_rest_peaks=rests,
        edge_error_ms=edges,
        finite_last_half_second_peak=float(np.max(abs(b[-fs // 2 :]))),
    )


if __name__ == "__main__":
    report = {}
    for name in ("demo", "boundary", "busy", "resets", "finite", "finite_reset"):
        report[name] = check(name)
    for name in ("duration", "mute", "hold", "loop"):
        try:
            check(name)
        except AssertionError as exc:
            # Reject each for actual/rule mismatch at its specified first observable deviation.
            n = {"duration": 19, "mute": 37, "hold": 1, "loop": 391}[name]
            assert exc.args and isinstance(exc.args[0], tuple) and exc.args[0][:2] == (name, n), exc
            report[name] = "detected at tick " + str(n)
        else:
            raise AssertionError("unexpected mutant pass: " + name)
    report["audio"] = audio()
    print(json.dumps(report, indent=2))
