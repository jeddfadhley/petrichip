"""S/PDIF transmitter hand-in: host side.

The net (spdif.pn) makes every bit and every edge. The host only feeds it:
  - each audio word as 3 bytes, LSB byte first, into channel 0's TX FIFO
    (6 host words per frame);
  - the message's validity flag into counter 3's reload register, one write,
    only when it differs from the previous message's (the net reloads the
    counter at the start of every frame);
  - in the first send(), one byte into channel 1's TX FIFO: the net's start
    trigger, after the first audio bytes are queued.
The chip's FIFO holds only 4 bytes, so the host plans every write on the
clock: the net's timing is fixed (UI ticks from the moment RUN is set), so
the clock on which each byte is loaded is known in advance. Reads are never
needed.
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NET = os.path.join(HERE, "spdif.pn")

V_COUNTER = 3
# Measured on the model (.tmp/calib.py): first UI tick 7 clocks after load()
# returns; then 8,8,8,8,8,9,(8 x6, 9)...; a FIFO word of a burst started at
# clock s is in the FIFO for edges >= s + 194 + 128 i.
TICK0 = 7
LAND = 193          # the write is applied on clock s + LAND + 128 i
WORD, CMD = 128, 76 # burst of n words lasts CMD + WORD * n clocks
MARGIN = 8          # clocks of safety on every planned edge


class Plan:
    def __init__(self, base):
        self.base = base            # bench.cycles when load() returned
        self.k0 = None              # tick index of the stream's first UI
        self.bytes = 0              # bytes pushed so far (global index)
        self.v = 0                  # value now in the validity reload register
        self.frames = 0             # frames given to the host so far
        self.started = False

    def tick(self, k):
        """Edge on which UI tick k puts its token in T."""
        return self.base + TICK0 + 8 * k + (k + 1) // 7

    def ui_edge(self, u, hop=1):
        return self.tick(self.k0 + u) + hop

    def load_edge(self, j):
        s, b = divmod(j, 3)
        u0 = 64 * s
        return self.ui_edge(u0 + (7, 23, 39)[b], (1, 2, 2)[b])

    def need_edge(self, j):
        """Latest edge byte j may first be seen on."""
        s, b = divmod(j, 3)
        if b == 0:
            return self.ui_edge(64 * s + 1)      # the net's "no more data" test
        return self.load_edge(j)

    def frame_v_edge(self, f):
        """Edge on which the net reloads the validity counter for frame f."""
        return self.ui_edge(128 * f + 2)


async def _wait_until(bench, c):
    if bench.cycles < c:
        await bench.run(c - bench.cycles)


async def setup(bench):
    await bench.load(NET)
    bench._spdif = Plan(bench.cycles)


async def _push_bytes(bench, P, data):
    """Push data (bytes for global indices P.bytes...) on time."""
    i = 0
    fifo = bench.fifo(0)
    while i < len(data):
        j = P.bytes
        now = bench.cycles
        best = None
        for n in range(1, min(8, len(data) - i) + 1):
            s = now
            for q in range(n):
                if j + q >= 4:
                    s = max(s, P.load_edge(j + q - 4) - LAND - WORD * q + MARGIN)
            ok = all(s + LAND + 1 + WORD * q <= P.need_edge(j + q) - MARGIN
                     for q in range(n)) if P.started else True
            if not ok:
                continue
            rate = n / (s + CMD + WORD * n - now)
            if best is None or rate > best[0]:
                best = (rate, n, s)
        if best is None:          # late: cannot happen with the margins tested
            n, s = 1, now
            for q in range(n):
                if j >= 4:
                    s = max(s, P.load_edge(j - 4) - LAND + MARGIN)
        else:
            _, n, s = best
        await _wait_until(bench, s)
        await bench.write_burst(fifo, data[i:i + n])
        P.bytes += n
        i += n


async def send(bench, msg):
    P = bench._spdif
    v = int(msg["validity"]) & 1
    data = []
    for left, right in msg["frames"]:
        for w in (int(left), int(right)):
            w &= 0xFFFFFF
            data += [w & 0xFF, w >> 8 & 0xFF, w >> 16]
    first = P.frames
    if v != P.v:
        if P.started:
            # land after the net read the old value for the previous frame
            # and before it reads it for this message's first frame
            lo = P.frame_v_edge(first - 1) + MARGIN
            await _wait_until(bench, lo - LAND)
        await bench.write(bench.rm["COUNTER"] + V_COUNTER, v)
        P.v = v
    if not P.started:
        head, data = data[:4], data[4:]
        await bench.write_burst(bench.fifo(0), head)
        P.bytes += len(head)
        s = bench.cycles
        await bench.push(1, 1)                       # start trigger
        seen = s + LAND + 1
        k = 0
        while P.tick(k) + 1 < seen:
            k += 1
        P.k0 = k
        P.started = True
    await _push_bytes(bench, P, data)
    P.frames += len(msg["frames"])


async def finish(bench):
    P = bench._spdif
    if P.started:
        # the closing transition is at UI0 of the subframe after the last
        await _wait_until(bench, P.ui_edge(128 * P.frames + 2) + 100)
