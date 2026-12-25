"""f04a (QUARUN): a strict decoder written from SPEC.md alone.

Samples: a list of ints, one per 20 ns (50 MHz); bit 0 is DATA.
Works on run lengths. Decisions on unclear points: see ../NOTES.md.
"""
import re

WIRES = ["DATA"]

_MASK1 = bytes(i & 1 for i in range(256))
_RUN_RE = re.compile(rb"\x00+|\x01+")
IDLE_MIN = 600


def _cls(n):
    """Class 1..4 for a run length, or None."""
    if 43 <= n <= 57:
        return 1
    if 91 <= n <= 109:
        return 2
    if 139 <= n <= 161:
        return 3
    if 187 <= n <= 213:
        return 4
    return None


def crc8(data):
    c = 0
    for b in data:
        c ^= b
        for _ in range(8):
            if c & 0x80:
                c = ((c << 1) ^ 0x2F) & 0xFF
            else:
                c = (c << 1) & 0xFF
    return c


def _to_bytes(samples):
    try:
        b = bytes(samples)
    except Exception:       # values outside 0..255: keep bit 0 only
        b = bytes((int(x) & 1) for x in samples)
    return b.translate(_MASK1)


def _runs(samples):
    b = _to_bytes(samples)
    out = []
    for m in _RUN_RE.finditer(b):
        s, e = m.span()
        out.append((b[s], e - s, s))
    return out


class _FrameError(Exception):
    def __init__(self, msg, at):
        super().__init__(msg)
        self.msg = msg
        self.at = at            # run index from which to search for idle


def _decode(samples):
    runs = _runs(samples)
    msgs, problems = [], []
    N = len(runs)
    if N == 0:
        return msgs, problems

    def skip(j):
        """Index just after the next low run >= 600 at or after j (or N)."""
        while j < N:
            if runs[j][0] == 0 and runs[j][1] >= IDLE_MIN:
                return j + 1
            j += 1
        return N

    def need(j, what):
        if j >= N - 1:
            raise _FrameError(f"message cut off: {what} is the last run of the capture"
                              f" (sample {runs[min(j, N - 1)][2]})", N)

    def frame(i):
        j = i
        # opening flag
        for k in range(2):
            need(j, "opening flag run")
            c = _cls(runs[j][1])
            if c is None:
                raise _FrameError(f"timing: opening flag run of {runs[j][1]} samples at "
                                  f"sample {runs[j][2]} in no class", j)
            if c != 4:
                raise _FrameError(f"opening flag not two 4U runs (run {k + 1} is {c}U at "
                                  f"sample {runs[j][2]})", j)
            j += 1
        syms = []
        while True:
            need(j, "body run")
            n = runs[j][1]
            c = _cls(n)
            if c is None:
                raise _FrameError(f"timing: body run of {n} samples at sample "
                                  f"{runs[j][2]} in no class", j)
            if c < 4:
                syms.append(c - 1)
                j += 1
                continue
            need(j + 1, "run after a 4U run")
            n2 = runs[j + 1][1]
            c2 = _cls(n2)
            if c2 == 1:
                syms.append(3)
                j += 2
            elif c2 == 4:
                second = j + 1
                j += 2
                break
            elif c2 is None:
                raise _FrameError(f"timing: run of {n2} samples at sample "
                                  f"{runs[j + 1][2]} in no class", j + 1)
            else:
                raise _FrameError(f"missing stuff: 4U data run followed by {c2}U at "
                                  f"sample {runs[j + 1][2]}", j + 1)
        # tail
        if runs[second][0] == 0:
            need(j, "tail run")
            c = _cls(runs[j][1])
            if c != 1:
                raise _FrameError(f"tail not 1U ({runs[j][1]} samples at sample "
                                  f"{runs[j][2]})", j)
            j += 1
        # idle after the frame (runs[j] is low and exists: need() guaranteed it)
        if j < N - 1 and runs[j][1] < IDLE_MIN:
            raise _FrameError(f"idle after frame only {runs[j][1]} samples at sample "
                              f"{runs[j][2]}", j)
        nxt = j + 1
        # content
        if len(syms) % 4:
            raise _FrameError(f"symbol count {len(syms)} not a multiple of 4", nxt)
        nb = len(syms) // 4
        if not 2 <= nb <= 17:
            raise _FrameError(f"frame has {nb} bytes (needs 2..17)", nxt)
        by = []
        for k in range(nb):
            s = syms[4 * k:4 * k + 4]
            by.append((s[0] << 6) | (s[1] << 4) | (s[2] << 2) | s[3])
        if crc8(by[:-1]) != by[-1]:
            raise _FrameError(f"check byte 0x{by[-1]:02X} wrong (expected "
                              f"0x{crc8(by[:-1]):02X})", nxt)
        return by[:-1], nxt

    if runs[0][0] != 0:
        problems.append("capture starts high")
    if runs[-1][0] != 0:
        problems.append("capture ends high (message cut off)")
    i = 0 if runs[0][0] == 0 else skip(0)
    while i < N:
        if runs[i][0] == 0:
            i += 1
            continue
        try:
            msg, i = frame(i)
            msgs.append(msg)
        except _FrameError as e:
            problems.append(e.msg)
            i = skip(e.at)
    return msgs, problems


def decode(samples):
    """(messages, problems); never raises."""
    try:
        return _decode(samples)
    except Exception as e:     # noqa: BLE001
        return [], [f"cannot decode input: {e!r}"]
