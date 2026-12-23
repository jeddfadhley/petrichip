"""SPEC 1.3b lean variant: its two rule changes, and that full and lean run
every net in nets/ identically (pncheck proves PINCLASH and OVERFLOW cannot
happen on them, and those are the only places the variants differ)."""
import os
import random
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from petri import Model, asm  # noqa: E402
from petri import config as C  # noqa: E402
from petri.config import SPEC, MID, BIG, lean_of, PRESETS  # noqa: E402
from petri.pncheck import check_text  # noqa: E402

NETS = Path(__file__).resolve().parents[2] / "nets"
NET_NAMES = sorted(p.stem for p in NETS.glob("*.pn"))

HDR = """
pin O = 0 low
pin Q = 1 low
place A* B* X Y
"""


def mk(body, cfg):
    m = Model(cfg)
    m.load(asm.assemble(HDR + body, cfg), run=True)
    return m


def test_presets():
    for base in ("spec", "mid", "big"):
        full, lean = PRESETS[base], PRESETS[base + "-lean"]
        assert not full.lean and lean.lean
        assert (full.places, full.rows, full.timed, full.counters, full.channels) == \
            (lean.places, lean.rows, lean.timed, lean.counters, lean.channels)
        assert full.row_words == lean.row_words and full.image_words == lean.image_words


@pytest.mark.parametrize("a,b,want", [
    ("high", "low", "toggle"),         # 1 | 2 = 3
    ("high", "high", "high"),
    ("low", "release", "float"),       # 2 | 5 = 7
    ("toggle", "release", "float"),
    ("release", "release", "release"),
])
def test_lean_pin_combine(a, b, want):
    body = f"A -> X do O {a}\nB -> Y do O {b}\n"
    full, lean = mk(body, SPEC), mk(body, lean_of(SPEC))
    full.pin_out, full.pin_oe = 0, 1
    lean.pin_out, lean.pin_oe = 0, 1
    rf, rl = full.step(), lean.step()
    assert rf.faults & C.F_PINCLASH and rl.faults & C.F_PINCLASH
    out, oe = rl.pins_out & 1, rl.oe & 1
    assert (out, oe) == {"toggle": (1, 1), "high": (1, 1), "float": (0, 0),
                         "release": (0, 0)}[want]


def test_lean_single_actor_same_as_full():
    body = "A -> X do O high\nB -> Y do Q low\nX -> A do O toggle\nY -> B do Q high\n"
    full, lean = mk(body, SPEC), mk(body, lean_of(SPEC))
    for _ in range(8):
        assert full.step() == lean.step()


def test_lean_two_producers_not_flagged():
    body = "A -> X\nB -> X\n"
    full, lean = mk(body, SPEC), mk(body, lean_of(SPEC))
    assert full.step().faults & C.F_OVERFLOW
    r = lean.step()
    assert not r.faults & C.F_OVERFLOW and r.marking == 0b0100


def test_lean_still_flags_kept_place():
    body = "A -> X\n"
    m = mk(body, lean_of(SPEC))
    m.marking |= 0b0100                  # X already marked and not consumed
    assert m.step().faults & C.F_OVERFLOW


# ------------------------------------------------------- nets: full == lean

def small_consts(text):
    """Shrink long numeric delays so random runs reach every state."""
    return re.sub(r"^(const \w+ = )(\d+)\s*$",
                  lambda m: m.group(1) + str(min(int(m.group(2)), 12)), text, flags=re.M)


def net_cfg(text):
    if re.search(r"^chan .*\bbridge\b", text, flags=re.M) or re.search(r"\binc \w", text):
        return C.FEAT                    # SPEC 1.5 feature nets
    chans = {int(x) for x in re.findall(r"^chan \w+ = (\d+)", text, flags=re.M)}
    return SPEC if not chans or max(chans) < SPEC.channels else MID


def lockstep(text, cfg, seed, clocks=4000):
    a = asm.assemble_full(text, cfg)
    ms = [Model(cfg), Model(lean_of(cfg))]
    for m in ms:
        m.load(a.words)
    rng = random.Random(seed)
    pins = rng.getrandbits(16)
    rate = rng.choice([0.01, 0.05, 0.2])
    for t in range(clocks):
        for b in range(16):
            if rng.random() < rate:
                pins ^= 1 << b
        if t % 97 == 0:                  # keep TX FIFOs fed, same bytes in both
            for k in range(cfg.channels):
                if len(ms[0].chans[k].tx) < cfg.fifo_depth:
                    byte = rng.randrange(256)
                    for m in ms:
                        m.chans[k].tx.append(byte)
        rf, rl = (m.step(pins) for m in ms)
        assert rf == rl, f"clock {t}: full {rf} != lean {rl}"
    assert ms[0].faults == 0
    return ms[0].fired_sticky


def safe(rep):
    return rep.info["complete"] and all(
        rep.verdict(p) == "PASS" for p in ("1-safety", "pin-driver exclusion"))


@pytest.mark.parametrize("name", NET_NAMES)
def test_net_full_equals_lean(name):
    text = (NETS / f"{name}.pn").read_text()
    for variant in (text, small_consts(text)):
        cfg = net_cfg(variant)
        rep = check_text(variant, cfg, name=name)
        if variant is not text and not safe(rep):
            continue                     # shrunk constants broke a timing assumption
        assert safe(rep), rep.text()
        fired = 0
        for seed in range(3):
            fired |= lockstep(variant, cfg, seed)
        assert fired, f"{name}: no row ever fired"
