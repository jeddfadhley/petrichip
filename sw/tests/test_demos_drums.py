"""Demo 8: polyrhythm drum machine (nets/demos/drums.pn), 3 against 4
against 5 synced by a bar token, and the WAV renderer drum_wav.py."""

import os
import sys
import wave

import pytest

from petri import SPEC, Model, asm
from test_demos_util import DEMOS, demo_text, pncheck

PINS = {"A": (8, 3), "B": (9, 4), "C": (10, 5)}


@pytest.mark.parametrize("L,W", [(600, 10), (1200, 7), (60 * 37, 30)])
def test_drums_exact(L, W):
    m = Model(SPEC)
    m.load(asm.assemble(demo_text("drums", L=L, W=W), SPEC))
    lv = [m.step(0).pins_out for _ in range(5 * L + 10)]
    for name, (p, k) in PINS.items():
        w = [x >> p & 1 for x in lv]
        rises = [t for t in range(1, len(w)) if w[t] and not w[t - 1]]
        falls = [t for t in range(1, len(w)) if not w[t] and w[t - 1]]
        # beats exactly on the L/k grid from the first downbeat, k per bar
        assert rises == [rises[0] + j * L // k for j in range(5 * k + 1)][:len(rises)]
        assert len(rises) == 5 * k + 1
        # every pulse exactly W wide
        assert all(f - r == W for r, f in zip(rises, falls))
    # all three loops hit together on every downbeat
    downs = [t for t in range(1, len(lv)) if all(lv[t] >> p & 1 and not lv[t - 1] >> p & 1
                                                 for p, _ in PINS.values())]
    assert downs == [downs[0] + j * L for j in range(6)]
    assert m.faults == 0


def test_drums_resync_after_disturbance():
    """Hold back loop C by deleting its token mid-bar and putting it back
    late (as a host could): the bar token makes A and B wait, and from the
    next bar all three are in step again."""
    L, W = 600, 10
    m = Model(SPEC)
    a = asm.assemble_full(demo_text("drums", L=L, W=W), SPEC)
    m.load(a.words)
    P = {n: i for i, n in enumerate(a.places) if n}
    for _ in range(L + 50):
        m.step(0)
    mark = m.marking
    c_place = [n for n in ("drums.C.HI", "drums.C.LO") if mark >> P[n] & 1][0]
    m.marking &= ~(1 << P[c_place])           # loop C stalls
    for _ in range(300):
        m.step(0)
    m.marking |= 1 << P["drums.C.DONE"]       # ... and is released as done
    lv = [m.step(0).pins_out for _ in range(3 * L)]
    downs = [t for t in range(1, len(lv)) if all(lv[t] >> p & 1 and not lv[t - 1] >> p & 1
                                                 for p, _ in PINS.values())]
    assert len(downs) >= 2 and downs[1] - downs[0] == L


def test_drum_wav(tmp_path):
    sys.path.insert(0, DEMOS)
    import drum_wav
    levels = drum_wav.run_pins(1200, 12, 2 * 1200)
    pcm, hits = drum_wav.render(levels, 1200 * 2 // 2)
    assert hits == [6, 8, 10]                 # 2 bars of 3, 4, 5
    out = tmp_path / "d.wav"
    drum_wav.write_wav(str(out), pcm, 1200)
    with wave.open(str(out)) as w:
        assert w.getframerate() == 1200 and w.getnframes() == len(pcm)


def test_pncheck_drums():
    rep = pncheck(demo_text("drums"), SPEC, "drums")
    assert rep.info["states"] == 961
