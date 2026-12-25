"""Invented-protocols round (INVENTED-PREREG.md): what every role shares.

Nothing here knows any protocol. Used, unchanged, by
  - the inventor's selftest (selftest.py), on its own reference file;
  - the organiser's agreement check (two decoders, one signal set);
  - the judge (stranger/invented.py judge) and the RTL rerun
    (test/test_wire_rtl.py), through the attempt.py shim of each hand-in.

A protocol's reference file (stranger/inv/<id>/ref.py, by its inventor):
    NAME, WIRES (1-4 names; wire k is bit k of a sample), IDLE (levels),
    RATE_TOL (>= 0.02), CORNERS (names; "nominal" among them),
    messages(rng), payload_bits(msg), encode(msgs, rng, corner=None),
    BROKEN = {name: f(msgs, rng) -> samples}, decode(samples).
A second decoder (stranger/inv/<id>/dec2.py, written from SPEC.md alone):
    WIRES, decode(samples).
decode(samples) -> (messages, problems): problems is a list of strings, empty
only if the whole capture is valid under the spec. A decoder ACCEPTS a
capture when problems is empty.

Samples are ints, one per 20 ns (50 MHz); bit k is wire k.
"""
import json
import math
import random

CLOCK_HZ = 50_000_000
MAX_WIRES = 4
MIN_RUN = 25                 # samples: no wire changes twice within 500 ns
MIN_IDLE_EDGES = 1000        # samples of idle at the start and the end of encode()
MAX_SAMPLES = 4_000_000      # the whole test signal (80 ms)
MIN_MSGS, MAX_MSGS = 8, 16
MAX_PAYLOAD_BITS = 128
MIN_RATE_TOL = 0.02
SPEC_MAX_LINES = 90
AGREE_SEEDS = ("agree-0", "agree-1", "agree-2")
PERTURB_SEEDS = ("agree-0", "agree-1")
PERTURB_PER_SEED = 24


def canon(msgs):
    """Messages in their JSON form (what is compared)."""
    return json.loads(json.dumps(msgs))


def mask_of(ref):
    return (1 << len(ref.WIRES)) - 1


def idle_value(ref):
    return sum((int(v) & 1) << k for k, v in enumerate(ref.IDLE))


def runs(samples, k):
    """Run lengths of wire k: [(level, length), ...]."""
    out = []
    prev, n = None, 0
    for s in samples:
        b = s >> k & 1
        if b == prev:
            n += 1
        else:
            if prev is not None:
                out.append((prev, n))
            prev, n = b, 1
    if prev is not None:
        out.append((prev, n))
    return out


def shortest_run(samples, nwires):
    """The shortest run on any wire, ignoring the first and last run of each."""
    best = None
    for k in range(nwires):
        r = runs(samples, k)
        for lvl, n in r[1:-1]:
            best = n if best is None or n < best else best
    return best


def shape_problems(ref, samples, what="signal"):
    """The envelope (ENVELOPE.md) checks on one encoded signal."""
    p = []
    if not isinstance(samples, list) or not samples:
        return [f"{what}: not a non-empty list"]
    if any(not isinstance(s, int) for s in samples[:1000]):
        return [f"{what}: samples must be ints"]
    m = mask_of(ref)
    bad = 0
    for s in set(samples):
        bad |= s & ~m
    if bad:
        p.append(f"{what}: bits {bad:#x} outside the {len(ref.WIRES)} wires")
    idle = idle_value(ref)
    if len(samples) > MAX_SAMPLES:
        p.append(f"{what}: {len(samples)} samples, more than {MAX_SAMPLES}")
    head = samples[:MIN_IDLE_EDGES]
    tail = samples[-MIN_IDLE_EDGES:]
    if any(s != idle for s in head):
        p.append(f"{what}: does not begin with {MIN_IDLE_EDGES} idle samples")
    if any(s != idle for s in tail):
        p.append(f"{what}: does not end with {MIN_IDLE_EDGES} idle samples")
    sr = shortest_run(samples, len(ref.WIRES))
    if sr is not None and sr < MIN_RUN:
        p.append(f"{what}: a wire changes twice within {sr} samples (< {MIN_RUN})")
    return p


def accepted(res):
    msgs, problems = res
    return not problems


def run_decoder(dec, samples):
    """decode() with its failures turned into a result: (msgs, problems)."""
    try:
        r = dec.decode(list(samples))
        msgs, problems = r
        msgs = canon(list(msgs))
        problems = [str(x) for x in problems]
        return msgs, problems
    except Exception as e:              # noqa: BLE001 - a decoder that raises rejects
        return None, [f"decoder raised {e!r}"]


# ------------------------------------------------------------ perturbations
# Mechanical damage, deterministic from a seed. Agreement on these is what
# shows that the spec decides every case; no outcome is required, only that
# both decoders give the same one.

def _from_runs(rs_by_wire, length, idle):
    """Rebuild samples from per-wire runs (each wire's runs sum to length)."""
    out = [0] * length
    for k, rs in rs_by_wire.items():
        pos = 0
        for lvl, n in rs:
            if lvl:
                for i in range(pos, min(pos + n, length)):
                    out[i] |= 1 << k
            pos += n
    return out


def _pad_idle(samples, idle):
    """At least MIN_IDLE_EDGES idle samples at both ends (a scaled capture
    keeps its idle margins)."""
    head = next((i for i, v in enumerate(samples) if v != idle), len(samples))
    tail = next((i for i, v in enumerate(reversed(samples)) if v != idle), len(samples))
    return ([idle] * max(0, MIN_IDLE_EDGES - head) + samples
            + [idle] * max(0, MIN_IDLE_EDGES - tail))


def _wire_runs(samples, nwires):
    return {k: runs(samples, k) for k in range(nwires)}


def perturb(ref, samples, kind, prng):
    """One damaged copy of samples. kind: drop_pulse, stretch, extra_pulse,
    truncate, scale_in, scale_out, swap_wires (falls back to drop_pulse on a
    one-wire protocol)."""
    n = len(ref.WIRES)
    idle = idle_value(ref)
    L = len(samples)
    rw = _wire_runs(samples, n)
    active = [k for k in range(n) if len(rw[k]) > 3]
    if kind == "swap_wires" and n < 2:
        kind = "drop_pulse"
    if kind in ("drop_pulse", "stretch", "extra_pulse") and not active:
        kind = "truncate"
    if kind == "drop_pulse":
        k = prng.choice(active)
        rs = list(rw[k])
        i = prng.randrange(1, len(rs) - 1)
        lvl, m = rs[i]
        rs[i] = (1 - lvl, m)                  # the run takes its neighbours' level
        rw[k] = rs
        return _from_runs(rw, L, idle), f"drop_pulse wire {k} run {i}"
    if kind == "stretch":
        k = prng.choice(active)
        rs = list(rw[k])
        i = prng.randrange(1, len(rs) - 1)
        lvl, m = rs[i]
        f = prng.choice((0.6, 1.4))
        d = max(1, int(round(m * f))) - m
        rs[i] = (lvl, m + d)
        lvl2, m2 = rs[-1]
        rs[-1] = (lvl2, max(1, m2 - d))
        rw[k] = rs
        return _from_runs(rw, L, idle), f"stretch wire {k} run {i} x{f}"
    if kind == "extra_pulse":
        k = prng.choice(active)
        rs = list(rw[k])
        cand = [i for i in range(1, len(rs) - 1) if rs[i][1] >= 6 * MIN_RUN] or \
               [i for i in range(1, len(rs) - 1)]
        i = prng.choice(cand)
        lvl, m = rs[i]
        w = max(MIN_RUN, min(m // 3, 4 * MIN_RUN))
        a = (m - w) // 2
        rs[i:i + 1] = [(lvl, a), (1 - lvl, w), (lvl, m - a - w)]
        rw[k] = [r for r in rs if r[1] > 0]
        return _from_runs(rw, L, idle), f"extra_pulse wire {k} in run {i}"
    if kind == "truncate":
        lo = MIN_IDLE_EDGES
        edges = [i for i in range(1, L) if samples[i] != samples[i - 1]]
        if len(edges) < 4:
            cut = L // 2
        else:
            j = prng.randrange(len(edges) // 4, 3 * len(edges) // 4)
            cut = edges[j] + 1
        cut = max(lo, cut)
        return samples[:cut] + [idle] * max(MIN_IDLE_EDGES, L - cut), f"truncate at {cut}"
    if kind in ("scale_in", "scale_out"):
        tol = float(ref.RATE_TOL)
        f = 1 + prng.choice((-1, 1)) * (0.5 * tol if kind == "scale_in" else 2.5 * tol)
        out = []
        for i in range(int(L * f)):
            out.append(samples[min(L - 1, int(i / f))])
        return _pad_idle(out, idle), f"{kind} x{f:.4f}"
    if kind == "swap_wires":
        a, b = prng.sample(range(n), 2)
        out = []
        for s in samples:
            x, y = s >> a & 1, s >> b & 1
            s &= ~((1 << a) | (1 << b))
            out.append(s | (y << a) | (x << b))
        return out, f"swap_wires {a}<->{b}"
    raise ValueError(kind)


KINDS = ("drop_pulse", "stretch", "extra_pulse", "truncate", "scale_out", "swap_wires")


def perturbations(ref, samples, seed):
    """PERTURB_PER_SEED damaged copies of samples: (name, samples)."""
    prng = random.Random(f"perturb:{seed}")
    out = []
    for i in range(PERTURB_PER_SEED):
        kind = KINDS[i % len(KINDS)]
        s, what = perturb(ref, samples, kind, prng)
        out.append((f"{seed}/p{i:02d}:{what}", s))
    return out


def scaled_nominal(ref, msgs, rng_seed):
    """The nominal signal scaled by 1 +- RATE_TOL / 2: inside tolerance, so
    a valid capture of msgs."""
    nom = ref.encode(msgs, random.Random(rng_seed), "nominal")
    prng = random.Random(f"scale:{rng_seed}")
    s, what = perturb(ref, nom, "scale_in", prng)
    return s, what


def signals(ref, seed):
    """The signal set for one seed: messages; every valid capture (random
    timing, every corner, the nominal scaled inside tolerance); every broken
    one. Returns (msgs, valid, broken) with lists of (name, samples)."""
    rng = random.Random(f"{seed}:messages")
    msgs = canon(ref.messages(rng))
    valid = [(f"{seed}/random", ref.encode(msgs, random.Random(f"{seed}:timing"), None))]
    for c in ref.CORNERS:
        valid.append((f"{seed}/corner:{c}", ref.encode(msgs, random.Random(f"{seed}:timing"), c)))
    s, what = scaled_nominal(ref, msgs, f"{seed}:timing")
    valid.append((f"{seed}/{what}", s))
    broken = [(f"{seed}/broken:{k}", f(msgs, random.Random(f"{seed}:broken:{k}")))
              for k, f in sorted(ref.BROKEN.items())]
    return msgs, valid, broken


def agreement(ref, decs, log=print):
    """The organiser's agreement check (INVENTED-PREREG.md, "Agreement").
    decs: {"ref": module, "dec2": module}. Returns (ok, lines)."""
    lines, bad = [], 0
    names = list(decs)

    def show(r):
        m, p = r
        return f"{'ACCEPT' if not p else 'REJECT'} {json.dumps(m)[:160]} {p[:2]}"
    for seed in AGREE_SEEDS:
        msgs, valid, broken = signals(ref, seed)
        for name, s in valid:
            res = {k: run_decoder(d, s) for k, d in decs.items()}
            ok = all(r[0] == msgs and not r[1] for r in res.values())
            bad += not ok
            lines.append(f"{'ok ' if ok else 'BAD'} valid  {name}: " + "; ".join(
                f"{k} {'accepts the messages' if (r[0] == msgs and not r[1]) else show(r)}"
                for k, r in res.items()))
        for name, s in broken:
            res = {k: run_decoder(d, s) for k, d in decs.items()}
            ok = all(not (r[0] == msgs and not r[1]) for r in res.values())
            bad += not ok
            lines.append(f"{'ok ' if ok else 'BAD'} broken {name}: " + "; ".join(
                f"{k} {'rejects' if not (r[0] == msgs and not r[1]) else 'ACCEPTS THE MESSAGES'}"
                for k, r in res.items()))
        if seed in PERTURB_SEEDS:
            for name, s in perturbations(ref, valid[0][1], seed):
                res = {k: run_decoder(d, s) for k, d in decs.items()}
                acc = {k: not r[1] for k, r in res.items()}
                same = len(set(acc.values())) == 1 and (
                    not acc[names[0]] or all(r[0] == res[names[0]][0] for r in res.values()))
                bad += not same
                lines.append(f"{'ok ' if same else 'BAD'} damage {name}: " + "; ".join(
                    f"{k} {show(r)}" for k, r in res.items()))
    idle = [idle_value(ref)] * 200_000
    res = {k: run_decoder(d, idle) for k, d in decs.items()}
    ok = all(r[0] == [] for r in res.values())
    bad += not ok
    lines.append(f"{'ok ' if ok else 'BAD'} idle: " + "; ".join(f"{k} {show(r)}" for k, r in res.items()))
    lines.append(f"{'AGREE' if not bad else 'DISAGREE'}: {bad} case(s) failed of {len(lines)}")
    return not bad, lines


# ------------------------------------------------------------ hand-ins
# TX (the chip sends): wire k is chip pin k (uio[k]); trace bit k.
# RX (the chip receives): wire k is ui_in[k]; trace bit 16 + k.

TX_TAIL_CLOCKS = 100_000
TX_MAX_CLOCKS = 16_000_000


def tx_wires(trace, nwires, start):
    m = (1 << nwires) - 1
    return [s & m for s in trace[start:]]


def rx_stimulus(ref, samples):
    return [s << 16 for s in samples], mask_of(ref) << 16


def judge_wire(decs, wire, msgs):
    """Both decoders on one capture: (ok, {name: (msgs, problems)})."""
    res = {k: run_decoder(d, wire) for k, d in decs.items()}
    ok = all(r[0] == msgs and not r[1] for r in res.values())
    return ok, res


if __name__ == "__main__":
    raise SystemExit(__doc__)
