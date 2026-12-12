"""Measure the loop's seam: picture (stills) and sound (the film's mix).

    python tools/loopcheck.py picture FRAME0.png FRAME1200.png [--steps A.png B.png ...]
        FRAME0: the film's frame 0 (mars at 0 s); FRAME1200: the seam variant's still of mars at 0 s (song time
        40 s, the frame after the last). --steps: consecutive frames (e.g. 1197, 1198, 1199, 0, 1, 2) to compare the
        step across the seam with the steps beside it.
    python tools/loopcheck.py audio MIX.wav [--bar 2.6666667] [--sections 2,2,2,2,1,2,2,2]
        MIX: the film's sound (vidgen render --audio-only writes output/<name>.wav). Loudness (integrated LUFS,
        true peak) comes from FFmpeg's ebur128 filter; the rest from the samples.

Needs numpy, Pillow and FFmpeg on the PATH (all come with vidgen). Plain numbers only; no pass or fail.
"""
from __future__ import annotations

import argparse
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

RATE = 48000


def load_image(path: Path) -> np.ndarray:
    """The picture as float RGB 0..255."""
    return np.asarray(Image.open(path).convert("RGB"), dtype=np.float64)


def image_diff(a: np.ndarray, b: np.ndarray) -> dict[str, float]:
    """Mean and largest absolute difference (0..255), the share of pixels off by more than 2 levels, PSNR (dB)."""
    d = np.abs(a - b)
    mse = float(np.mean(d ** 2))
    return {"mean": float(d.mean()), "max": float(d.max()), "share_over_2": float(np.mean(d.max(axis=2) > 2)),
            "psnr_db": float("inf") if mse == 0 else 10 * np.log10(255 ** 2 / mse)}


def picture(args: argparse.Namespace) -> None:
    """Print the difference between the seam's two frames (and between consecutive frames, with --steps)."""
    a, b = load_image(args.frame0), load_image(args.frame1200)
    print(f"{args.frame0.name} vs {args.frame1200.name}: {fmt(image_diff(a, b))}")
    if args.steps:
        imgs = [load_image(p) for p in args.steps]
        for p, q, x, y in zip(args.steps, args.steps[1:], imgs, imgs[1:]):
            print(f"step {p.name} -> {q.name}: {fmt(image_diff(x, y))}")


def fmt(d: dict[str, float]) -> str:
    """One line of image_diff's numbers."""
    return (f"mean |diff| {d['mean']:.3f}, max {d['max']:.0f}, pixels off by >2 levels {100 * d['share_over_2']:.2f} %, "
            f"PSNR {d['psnr_db']:.1f} dB")


def decode(path: Path) -> np.ndarray:
    """The file as float32 stereo at 48 kHz, shape (n, 2)."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(RATE), "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32).reshape(-1, 2).astype(np.float64)


def ebur128(path: Path, mono: bool = False) -> tuple[float, float]:
    """Integrated loudness (LUFS) and true peak (dBTP) by FFmpeg."""
    af = ("pan=mono|c0=0.5*c0+0.5*c1," if mono else "") + "ebur128=peak=true"
    err = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-af", af, "-f", "null", "-"],
                         check=True, capture_output=True, text=True, encoding="utf-8").stderr
    summary = err[err.rfind("Summary:"):]
    lufs = float(re.search(r"I:\s+(-?[\d.]+) LUFS", summary).group(1))
    peak = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    return lufs, float(peak.group(1)) if peak else float("nan")


def band_db(x: np.ndarray, lo: float, hi: float) -> float:
    """Power in [lo, hi) Hz of a mono signal, dB (relative)."""
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    return 10 * np.log10(spec[(f >= lo) & (f < hi)].sum() + 1e-20)


BANDS = [(20, 60, "sub 20-60"), (60, 250, "low 60-250"), (250, 2000, "mid 250-2k"), (2000, 5000, "presence 2-5k"), (5000, 16000, "air 5k-16k")]


def audio(args: argparse.Namespace) -> None:
    """Print the mix's loudness, bands, sections and the seam's level, sample and spectrum steps."""
    x = decode(args.mix)
    n = len(x)
    lufs, peak = ebur128(args.mix)
    mono_lufs, _ = ebur128(args.mix, mono=True)
    # a mono fold-down (L + R) / 2 of a centred sound measures 3.01 dB under the stereo file (one channel, not two):
    # the loss beyond that is what the fold-down cancels
    print(f"length {n / RATE:.3f} s; integrated {lufs:.1f} LUFS, true peak {peak:.1f} dBTP; mono fold-down {mono_lufs:.1f} LUFS, "
          f"loss beyond the 3.01 dB of one channel {mono_lufs - lufs + 3.01:+.1f} dB")
    m = x.mean(axis=1)
    side = (x[:, 0] - x[:, 1]) / 2
    print(f"side/mid power {10 * np.log10((side ** 2).sum() / (m ** 2).sum()):.1f} dB; L/R correlation {np.corrcoef(x[:, 0], x[:, 1])[0, 1]:.2f}")
    spec = np.abs(np.fft.rfft(m)) ** 2
    f = np.fft.rfftfreq(len(m), 1 / RATE)
    total = spec[(f >= 20) & (f < 16000)].sum()
    print("band shares of the power: " + ", ".join(f"{name} {100 * spec[(f >= lo) & (f < hi)].sum() / total:.1f} %" for lo, hi, name in BANDS))
    # sections: RMS level per section (dB relative to the whole) and brightness (2-5 kHz and >5 kHz against the whole)
    bars = [int(b) for b in args.sections.split(",")]
    edges = np.cumsum([0] + bars) * args.bar
    whole = 10 * np.log10(np.mean(m ** 2))
    print("sections (RMS vs the whole; presence 2-5k and mud <250 Hz as shares of the section's power):")
    for i in range(len(bars)):
        seg = m[int(edges[i] * RATE):int(edges[i + 1] * RATE)]
        sp = np.abs(np.fft.rfft(seg)) ** 2
        ff = np.fft.rfftfreq(len(seg), 1 / RATE)
        tot = sp[(ff >= 20) & (ff < 16000)].sum()
        mud = 100 * sp[(ff >= 20) & (ff < 250)].sum() / tot
        pres = 100 * sp[(ff >= 2000) & (ff < 5000)].sum() / tot
        print(f"  {i + 1}: bars {sum(bars[:i]) + 1}-{sum(bars[:i + 1])}  {10 * np.log10(np.mean(seg ** 2)) - whole:+5.1f} dB  "
              f"mud {mud:4.1f} %  presence {pres:4.2f} %")
    # the seam: the loop played twice, the level in 50 ms windows across the join, and the spectra either side
    twice = np.concatenate([m, m])
    win = int(0.05 * RATE)
    lev = lambda s: 20 * np.log10(np.sqrt(np.mean(s ** 2)) + 1e-12)
    across = [lev(twice[n + k * win:n + (k + 1) * win]) for k in range(-6, 6)]
    steps = np.abs(np.diff([lev(m[k * win:(k + 1) * win]) for k in range(n // win)]))
    seam_step = abs(lev(twice[n - win:n]) - lev(twice[n:n + win]))
    print("level in 50 ms windows, 0.3 s before to 0.3 s after the seam (dB): " + " ".join(f"{v:.1f}" for v in across))
    print(f"step across the seam {seam_step:.2f} dB; steps between neighbouring windows elsewhere: median {np.median(steps):.2f}, "
          f"95th percentile {np.percentile(steps, 95):.2f}, largest {steps.max():.2f} dB")
    jump = abs(twice[n] - twice[n - 1])
    d1 = np.abs(np.diff(m))
    print(f"sample step at the seam {jump:.5f} (full scale 1); elsewhere median {np.median(d1):.5f}, 99.9th percentile {np.percentile(d1, 99.9):.5f}")
    half = int(0.5 * RATE)
    a, b = twice[n - half:n], twice[n:n + half]
    print("spectrum, last 0.5 s vs first 0.5 s (band dB, after minus before): " + ", ".join(
        f"{name} {band_db(b, lo, hi) - band_db(a, lo, hi):+.1f}" for lo, hi, name in BANDS))
    # the same comparison for every other bar line, to show what a bar line normally does
    diffs = []
    for k in range(1, int(n / RATE / args.bar)):
        c = int(k * args.bar * RATE)
        if c - half < 0 or c + half > n:
            continue
        diffs.append([band_db(m[c:c + half], lo, hi) - band_db(m[c - half:c], lo, hi) for lo, hi, _ in BANDS])
    diffs = np.abs(np.array(diffs))
    print("  at the other bar lines (median |dB|): " + ", ".join(f"{name} {v:.1f}" for (_, _, name), v in zip(BANDS, np.median(diffs, axis=0))))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("picture")
    p.add_argument("frame0", type=Path)
    p.add_argument("frame1200", type=Path)
    p.add_argument("--steps", type=Path, nargs="*")
    a = sub.add_parser("audio")
    a.add_argument("mix", type=Path)
    a.add_argument("--bar", type=float, default=8 / 3)
    a.add_argument("--sections", default="2,2,2,2,1,2,2,2")
    args = ap.parse_args()
    picture(args) if args.cmd == "picture" else audio(args)


if __name__ == "__main__":
    main()
