"""Render nets/demos/drums.pn to a WAV file: run the net on the PetriChip
model with one clock per audio sample (a 24 kHz chip clock), and turn each
rising edge on the three pins into a drum hit (PA kick, PB snare, PC hat).
The pins themselves are clicks; the synth only gives each a voice.

    python3 nets/demos/drum_wav.py [out.wav] [--bars N] [--rate HZ]

Standard library only. Under a second of model time per 2-second bar."""
import argparse
import math
import os
import random
import struct
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "sw"))

from petri import SPEC, Model, asm  # noqa: E402

PINS = (8, 9, 10)


def run_pins(L, W, clocks):
    """Pin levels per clock: list of 3-tuples (PA, PB, PC)."""
    with open(os.path.join(HERE, "drums.pn")) as f:
        text = f.read()
    text = text.replace("const L = 48000", f"const L = {L}").replace("const W = 240", f"const W = {W}")
    m = Model(SPEC)
    m.load(asm.assemble(text, SPEC))
    out = []
    for _ in range(clocks):
        po = m.step(0).pins_out
        out.append(tuple(po >> p & 1 for p in PINS))
    return out


def voice(kind, rate, rng):
    n = int(rate * {"kick": 0.35, "snare": 0.2, "hat": 0.06}[kind])
    s = []
    ph = 0.0
    for i in range(n):
        t = i / rate
        if kind == "kick":
            f = 50 + 100 * math.exp(-t * 30)
            ph += 2 * math.pi * f / rate
            v = math.sin(ph) * math.exp(-t * 9)
        elif kind == "snare":
            v = (0.6 * (rng.random() * 2 - 1) + 0.4 * math.sin(2 * math.pi * 185 * t)) * math.exp(-t * 22)
        else:
            v = (rng.random() * 2 - 1) * math.exp(-t * 70)
        s.append(v)
    if kind == "hat":                         # crude high-pass: first difference
        s = [b - a for a, b in zip([0.0] + s, s)]
    return s


def render(levels, rate):
    rng = random.Random(1)
    voices = [voice(k, rate, rng) for k in ("kick", "snare", "hat")]
    gains = (0.55, 0.35, 0.3)
    mix = [0.0] * (len(levels) + rate // 2)
    hits = [0, 0, 0]
    prev = (0, 0, 0)
    for t, lv in enumerate(levels):
        for k in range(3):
            if lv[k] and not prev[k]:
                hits[k] += 1
                for i, v in enumerate(voices[k]):
                    mix[t + i] += gains[k] * v
        prev = lv
    peak = max(1e-9, max(abs(x) for x in mix))
    pcm = [int(32000 * x / peak) for x in mix]
    return pcm, hits


def write_wav(path, pcm, rate):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", x) for x in pcm))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", nargs="?", default="drums.wav")
    ap.add_argument("--bars", type=int, default=4)
    ap.add_argument("--rate", type=int, default=24000, help="chip clock = sample rate")
    a = ap.parse_args(argv)
    L = 2 * a.rate // 60 * 60                 # 2-second bar, multiple of 60
    levels = run_pins(L, a.rate // 100, a.bars * L)
    pcm, hits = render(levels, a.rate)
    write_wav(a.out, pcm, a.rate)
    print(f"{a.out}: {a.bars} bars, L = {L} clocks, hits kick/snare/hat = {hits}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
