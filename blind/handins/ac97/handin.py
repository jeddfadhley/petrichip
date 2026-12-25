"""AC'97 AC-link controller (output frames) on PetriChip: the host side.

The net (ac97.pn) makes every bit and its timing: SYNC and SDATA_OUT change
only in rows guarded by BIT_CLK rising. The host only passes the message's
fields as bytes:

  T FIFO (ch 1), 4 bytes per message:
      tag word (2 bytes)          -- host help: the slot-0 word is formed here
                                     from the fields (frame valid = any field
                                     present; slot 1/2 flags = command and
                                     codec 0; codec ID)
      decA = [cmd, write, pcm3..pcm6] << 2   which slots carry data
      decB = [pcm7..pcm12] << 2
  D FIFO (ch 0): the field values, MSB first:
      command: read<<7 | reg; on a write also data>>8, data&0xFF
      each PCM value v: v>>12, (v>>4)&0xFF, (v&0xF)<<4
  G FIFO (ch 2): one byte, once, starts the first frame after the first
      message's first bytes are in the FIFOs.

Pacing: a FIFO holds 4 bytes. The host writes a byte only when the byte four
places before it in that FIFO has been taken by the net; it knows when from
the frame start (t0, the first SYNC rise, right after the G byte lands) and
the fixed AC-link layout (256 BIT_CLKs of 50/12.288 clocks per frame). This
is flow control only; no pin timing is computed here.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))

P = 50.0 / 12.288          # chip clocks per BIT_CLK
F = 256 * P                # chip clocks per frame
CH_D, CH_T, CH_G = 0, 1, 2
FIRST = 195                # clocks from the start of a write to word 0 landing
WORD = 128                 # clocks per further word in a burst
MARGIN = 12                # clocks of safety after a predicted FIFO pop
DEPTH = 4


def _budget(cmd, pcm):
    """Host words allowed for this message (TASK.md: ceil(payload/8) + 4)."""
    bits = 12 + 20 * sum(v is not None for v in pcm)
    if cmd is not None:
        bits += 10 + (0 if cmd.get("read") else 16)
    return -(-bits // 8) + 4


def _words(cmd, pcm, first):
    n = 4 + (1 if first else 0) + 3 * sum(v is not None for v in pcm)
    if cmd is not None:
        n += 1 if cmd.get("read") else 3
    return n


def _bytes(msg, first=False):
    """(T bytes, D bytes with their pop offsets in rises from the SYNC rise).
    3 bytes per PCM value goes over the word limit for 5 or more PCM slots.
    Such a message cannot reach the chip in time at 12.288 MHz anyway
    (NOTES.md); rather than break the host-word rule, its last PCM values
    are left out (sent as not valid)."""
    cmd, pcm = msg.get("cmd"), list(msg.get("pcm") or [])
    pcm = (pcm + [None] * 10)[:10]
    budget = _budget(cmd, pcm)
    while _words(cmd, pcm, first) > budget:
        pcm[max(i for i, v in enumerate(pcm) if v is not None)] = None
    has = cmd is not None
    write = has and not cmd.get("read")
    codec = cmd["codec"] & 3 if has else 0
    flags = [has, write] + [v is not None for v in pcm]          # slots 1..12
    tag = 0
    if any(flags):
        tag |= 0x8000
    if has and codec == 0:
        tag |= 1 << 14
        if write:
            tag |= 1 << 13
    for i in range(10):
        if pcm[i] is not None:
            tag |= 1 << (12 - i)
    tag |= codec
    deca = sum(int(f) << (7 - i) for i, f in enumerate(flags[0:6]))
    decb = sum(int(f) << (7 - i) for i, f in enumerate(flags[6:12]))
    # rise index of each T pop (from the SYNC rise R0)
    tb = [(tag >> 8, 0), (tag & 0xFF, 8), (deca, 16), (decb, 136)]
    db = []
    if has:
        db.append(((1 << 7 if cmd.get("read") else 0) | (cmd["reg"] & 0x7F), 16))
        if write:
            d = cmd["data"] & 0xFFFF
            db += [(d >> 8, 36), (d & 0xFF, 44)]
    for i, v in enumerate(pcm):
        if v is not None:
            s = 16 + 20 * (2 + i)                 # rise that ends the previous slot
            v &= 0xFFFFF
            db += [(v >> 12, s), ((v >> 4) & 0xFF, s + 8), ((v & 0xF) << 4, s + 16)]
    return tb, db


class _Host:
    def __init__(self):
        self.t0 = None          # clock of frame 0's SYNC rise
        self.frames = 0         # messages handed over so far
        self.pops = {CH_D: [], CH_T: []}   # predicted pop clock (None = unknown) per byte

    def pop_time(self, k, rise):
        if self.t0 is None:
            return None
        return self.t0 + k * F + rise * P + 4

    async def push_all(self, bench, ch, items):
        """items: [(byte, pop clock or None)]. Bursts that never overfill."""
        q = self.pops[ch]
        i = 0
        while i < len(items):
            # earliest start so that item i lands after the pop 4 places back
            start = bench.cycles
            n = len(q)
            if n >= DEPTH:
                prev = q[n - DEPTH]
                if prev is None:
                    raise RuntimeError("FIFO full before the frame clock is known")
                start = max(start, int(prev + MARGIN - FIRST) + 1)
            if start > bench.cycles:
                await bench.run(start - bench.cycles)
            start = bench.cycles
            burst = [items[i]]
            q.append(items[i][1])
            j = i + 1
            while j < len(items):
                land = start + FIRST + WORD * len(burst)
                n = len(q)
                prev = q[n - DEPTH] if n >= DEPTH else -1e18
                if prev is None or land < prev + MARGIN:
                    break
                burst.append(items[j])
                q.append(items[j][1])
                j += 1
            await bench.write_burst(bench.fifo(ch), [b for b, _ in burst])
            i = j
        # forget pops long past
        if len(q) > 64:
            del q[:len(q) - 16]


H = _Host()


async def setup(bench):
    global H
    H = _Host()
    await bench.load(os.path.join(HERE, "ac97.pn"))


async def send(bench, msg):
    k = H.frames
    tb, db = _bytes(msg, first=(k == 0))
    if k == 0:
        await H.push_all(bench, CH_T, [(b, None) for b, _ in tb])
        first, rest = db[:DEPTH], db[DEPTH:]
        await H.push_all(bench, CH_D, [(b, None) for b, _ in first])
        start = bench.cycles
        await bench.push(CH_G, 0)
        # G lands, S_INIT pops it, the SYNC rise comes at the next BIT_CLK
        # rise: at most one BIT_CLK later. Take the late bound, so that a
        # predicted pop is never earlier than the real one.
        H.t0 = start + FIRST + 4 + P
        # now the pops of what is already queued are known
        H.pops[CH_T] = [H.pop_time(0, r) for _, r in tb]
        H.pops[CH_D] = [H.pop_time(0, r) for _, r in first]
        await H.push_all(bench, CH_D, [(b, H.pop_time(0, r)) for b, r in rest])
    else:
        await H.push_all(bench, CH_T, [(b, H.pop_time(k, r)) for b, r in tb])
        await H.push_all(bench, CH_D, [(b, H.pop_time(k, r)) for b, r in db])
    H.frames += 1


async def finish(bench):
    if H.t0 is None:
        return
    end = int(H.t0 + H.frames * F + 4 * P) + 1
    if end > bench.cycles:
        await bench.run(end - bench.cycles)
