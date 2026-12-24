#!/usr/bin/env python3
"""Every library net that fits the shipped chip and has pins, on the shipped Verilog.

    python3 scripts/all-nets/run.py [net ...]        needs Verilator and pytest

Writes evidence/all-nets/run.txt when all nets are run. Exits 1 if any net differs
from the model, or if a control is not noticed. A cleared bit may change nothing that
can be seen (notes/ALL-NETS.md), so of its three each net must notice at least one."""
import glob
import multiprocessing
import os
import random
import sys
import time

import nets
from pads import LAY, RM, ROOT, SHIP, Differ, Setup, asm, made, mutant, real_model

LEFT_OUT = {"uart_spi_bridge4": "needs a larger core", "gpib_bus": "no pins, for the checker only",
            "token_ring_system": "no pins, for the checker only",
            "i2c_referee_36": "a smaller i2c_referee; it runs beside it and is not counted"}
W = SHIP.row_words
RULES = [("a wait lasts one clock longer", 'delay=g("DELAY") if timed', 'delay=g("DELAY") + 1 if timed'),
         ("a row that lost a conflict fires too", "if not (r.IN & seen):", "if True:"),
         ("`fall` needs only a low level", "C.PG_FALL: lv == 0 and pv == 1", "C.PG_FALL: lv == 0")]


def clean():
    for m in made:
        m.close()
    made.clear()
    Setup.flip = Setup.chip = Setup.model = None
    Setup.idle, Setup.shared, Setup.watch = 0xFFFF, False, False


def noticed(stimulus):
    """Run it again with something wrong. Where the difference showed, or None."""
    try:
        try:
            stimulus()
        except AssertionError:                  # a partner's check failed first: still compare the ends
            pass
        for m in made:
            m.finish()
    except Differ as e:
        return str(e)
    finally:
        clean()


def one(i):
    """A net and its controls. Returns the text and what counts."""
    stimulus, what = nets.NETS[i]
    name, out = stimulus.__name__, []
    nets.install(real_model.Model)
    try:
        stimulus()
        ends = [(tuple(m.words), m.finish(), m.compared, m.fired_ever) for m in made]
    except Differ as e:
        clean()
        return f"{name:17} DIFFERS: {e}", dict(name=name, bad=1)
    clean()
    for _, fired, _, seen in ends:
        assert fired == seen                    # FIRED on the chip, and the model's own record
    names = ["i2c_referee", "i2c_referee_36"] if name == "i2c_referee" else [name]
    for k, net in enumerate(names):
        mine = ends[k::len(names)]
        fired = [any(e[1] >> r & 1 for e in mine) for r in range(SHIP.rows)]
        rows = [r for r in range(SHIP.rows) if any(mine[0][0][r * W:r * W + W])]
        never = [asm.assemble_full(source(net), SHIP).symbols["rows"][r] for r in rows if not fired[r]]
        out.append(f"{net:17} same on {sum(e[2] for e in mine):7,} clocks, loads {len(mine):2}, "
                   f"rows {sum(fired):2}/{len(rows):2}  {what}")
        out += [f"    never fired: {n}" for n in never]
    clocks = sum(e[2] for e in ends[::len(names)])

    # controls
    rng, words = random.Random(name), ends[0][0]
    bits = [(r * W + w, b) for r in range(SHIP.rows) if ends[0][1] >> r & 1 for w in range(W)
            for b in range(16) if words[r * W + w] >> b & 1]
    flips, missed = rng.sample(bits, 3), []
    for f in flips:
        Setup.flip = f
        where = noticed(stimulus)
        out.append(f"    bit {f[1]:2} of word {f[0] % W} of row {f[0] // W:2} cleared: {where or 'NOT NOTICED'}")
        missed += [f"{name}: bit {f}"] * (where is None)
    empty = [0] * LAY["MARK"] + list(words[LAY["MARK"]:])
    for side in ("chip", "model"):
        setattr(Setup, side, empty)
        where = noticed(stimulus)
        out.append(f"    no rows in the {side}: {where or 'NOT NOTICED'}")
        missed += [f"{name}: empty {side}"] * (where is None)
    rules = []
    for label, old, new in RULES:
        nets.install(mutant(old, new))
        where = noticed(stimulus)
        out.append(f"    model where {label}: {where or 'no difference'}")
        rules.append(where is not None)
    return "\n".join(out), dict(name=name, bad=0, clocks=clocks, missed=missed, rules=rules)


def source(net):
    for d in ("nets", "nets/demos"):
        p = os.path.join(ROOT, d, net + ".pn")
        if os.path.exists(p):
            with open(p) as f:
                return f.read()


def ring():
    nets.install(real_model.Model)
    got = nets.ring_disturbed()
    for m in made:
        m.finish()
    clean()
    return got


def main():
    files = sorted(os.path.basename(p)[:-3] for d in ("nets", "nets/demos") for p in glob.glob(f"{ROOT}/{d}/*.pn"))
    names = [f.__name__ for f, _ in nets.NETS]
    assert sorted(names) == [f for f in files if f not in LEFT_OUT], "a net of the library has no test"
    want = sys.argv[1:] or names
    lines, t = [], time.time()

    def say(s):
        print(s, flush=True)
        lines.append(s)
    say(f"{len(files)} .pn files in nets/ and nets/demos/. Left out: " +
        "; ".join(f"{k} ({v})" for k, v in LEFT_OUT.items()) + ".")
    say(f"{len(names)} nets: {', '.join(names)}")
    say("Chip: src/tt_um_petrichip.v and src/petrichip_core.v. Compared on every clock: uo_out[6:0], uio_out, uio_oe.\n")
    with multiprocessing.Pool(2) as pool:
        r3 = pool.apply_async(ring) if "token_ring" in want else None
        res = []
        for text, info in pool.imap(one, [names.index(n) for n in want]):
            say(text)
            res.append(info)
        r3 = r3 and r3.get()
    good = [r for r in res if not r["bad"]]
    missed = [x for r in good for x in r["missed"]]
    say(f"\n{len(good)} of {len(want)} nets the same as the model, {sum(r['clocks'] for r in good):,} clocks compared")
    say(f"One bit cleared in a loaded row: {3 * len(good) - sum(': bit' in m for m in missed)} of {3 * len(good)} noticed")
    say(f"Rows in one side only: {2 * len(good) - sum(': empty' in m for m in missed)} of {2 * len(good)} noticed")
    for k, (label, _, _) in enumerate(RULES):
        blind = [r["name"] for r in good if not r["rules"][k]]
        say(f"Model where {label}: noticed by {len(good) - len(blind)} of {len(good)} nets" +
            (f"; not by {', '.join(blind)}" if blind else ""))
    if r3:
        for what, (tokens, drivers) in zip(("start frames that end with chip select high",
                                            "one status read while the ring runs"), r3):
            say(f"Ring, {what}: {tokens} chips held a token at once, {drivers} drove the line at once")
    for m in missed:
        say("NOT NOTICED " + m)
    print(f"{time.time() - t:.0f} s")
    if want == names:
        path = os.path.join(ROOT, "evidence", "all-nets", "run.txt")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("\n".join(lines) + "\n")
    blind = [r for r in good if sum(": bit" in m for m in r["missed"]) == 3 or any(": empty" in m for m in r["missed"])]
    unused = want == names and not all(any(r["rules"][k] for r in good) for k in range(len(RULES)))
    sys.exit(bool(blind or len(good) < len(want) or unused or r3 and min(map(max, r3)) < 2))


if __name__ == "__main__":
    main()
