"""f18b (Seesaw): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 EAST, bit 1 WEST.
"""
from itertools import groupby

WIRES = ["EAST", "WEST"]
Q, E, W, X = 0, 1, 2, 3
_NAME = "QEWX"


def _runs(samples):
    out = []
    for k, g in groupby(s & 3 for s in samples):
        out.append((k, sum(1 for _ in g)))
    return out


def _finish(pulses, start, problems, messages):
    """pulses: wire label (E/W) of each pulse of the message, in order."""
    bursts = [(k, sum(1 for _ in g)) for k, g in groupby(pulses)]
    ok = True
    if bursts[0][0] != E:
        problems.append(f"sample {start}: first burst not on EAST")
        ok = False
    for bi, (_, n) in enumerate(bursts):
        if n > 8:
            problems.append(f"sample {start}: burst {bi} has {n} pulses (> 8)")
            ok = False
    if not ok:
        return
    nb = len(bursts)
    if nb < 6 or (nb - 2) % 4:
        problems.append(f"sample {start}: {nb} bursts (need >= 6 and B-2 divisible by 4)")
        return
    digits = [n - 1 for _, n in bursts]
    c = 0
    for d in digits[:-2]:
        c = (c * 8 + d) % 61
    if 8 * digits[-2] + digits[-1] != c:
        problems.append(f"sample {start}: check digits {digits[-2:]} != {c}")
        return
    vals = []
    for j in range(0, nb - 2, 4):
        a, b, cc, d = digits[j:j + 4]
        vals.append(512 * a + 64 * b + 8 * cc + d)
    messages.append(vals)


def _decode(samples):
    messages, problems = [], []
    if not samples:
        return messages, problems
    runs = _runs(samples)
    nr = len(runs)
    i = 0
    pos = 0
    if runs[0][0] != Q:
        problems.append(f"sample 0: first sample is {_NAME[runs[0][0]]}, not Q (rule 1)")
    else:
        pos += runs[0][1]
        i = 1
    while i < nr:
        start = pos
        pulses = []
        bad = False
        prev = None
        while i < nr:
            lab, n = runs[i]
            last = i == nr - 1
            if lab == Q:
                if n >= 600:
                    pos += n
                    i += 1
                    break
                if last:
                    problems.append(f"sample {pos}: final Q run of {n} < 600, message cut off")
                    bad = True
                elif not 28 <= n <= 60:
                    problems.append(f"sample {pos}: Q run of {n} samples fits no window")
                    bad = True
            elif lab == X:
                problems.append(f"sample {pos}: both wires high ({n} samples)")
                bad = True
                if last:
                    problems.append(f"sample {pos}: capture ends not Q, message cut off")
            else:
                if prev in (E, W) and prev != lab:
                    problems.append(f"sample {pos}: {_NAME[prev]} run directly next to "
                                    f"{_NAME[lab]} run")
                    bad = True
                if not 28 <= n <= 60:
                    problems.append(f"sample {pos}: {_NAME[lab]} run of {n} samples "
                                    "is not a pulse")
                    bad = True
                pulses.append(lab)
                if last:
                    problems.append(f"sample {pos}: capture ends with a wire high, "
                                    "message cut off")
                    bad = True
            prev = lab
            pos += n
            i += 1
        if not bad:
            if pulses:
                _finish(pulses, start, problems, messages)
            else:
                problems.append(f"sample {start}: message without pulses")
    return messages, problems


def decode(samples):
    try:
        return _decode(samples)
    except Exception as e:  # noqa: BLE001
        return [], [f"decoder could not parse capture: {e!r}"]
