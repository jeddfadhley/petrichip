"""Dry-run case: nets/uart_tx.pn against sigrok's `uart` decoder.

In a real round this file is split in two: the examiner's hidden test
(messages, expected, limits, broken) and the programmer's hand-in (the net,
setup, send, finish). Here one file plays both so the pipeline can be tried.
"""

NET = "nets/uart_tx.pn"
DECODER = "uart"
CHANNELS = {"rx": 8}                     # decoder channel id -> engine pin (UTX)
OPTIONS = {"baudrate": 115200}
ANNOTATION = "rx-data"
B = 434                                  # clocks per bit at 50 MHz
TOL = 0.02                               # 115200 baud +-2 % at the last edge of a frame


# ---- hidden-test side
def messages(rng):
    return [[rng.randrange(256) for _ in range(rng.randint(1, 6))] for _ in range(rng.randint(8, 16))]


def payload_bits(msg):
    return 8 * len(msg)


def expected(msgs):
    return [f"{b:02X}" for m in msgs for b in m]


def _frames(samples):
    """Start-bit sample numbers and the edges inside each 10-bit frame."""
    frames, t, n = [], 1, len(samples)
    while t < n:
        if samples[t - 1] & 1 and not samples[t] & 1:
            edges = [u for u in range(t + 1, min(t + 10 * B - B // 2, n))
                     if (samples[u] ^ samples[u - 1]) & 1]
            frames.append((t, edges))
            t += 10 * B - B // 2
        else:
            t += 1
    return frames


def limits(samples, msgs):
    """What the decoder does not check: bit edges on the bit grid, a full stop
    bit, the line idle high before and after."""
    bad = []
    if not samples[0] & 1 or not samples[-1] & 1:
        bad.append("line not idle high at the ends")
    fr = _frames(samples)
    for i, (t0, edges) in enumerate(fr):
        for e in edges:
            k = round((e - t0) / B)
            if abs((e - t0) - k * B) > TOL * B * max(k, 1) / 10 + 1:
                bad.append(f"frame {i}: edge {e - t0} clocks after start, off the {B}-clock grid")
                break
        if i + 1 < len(fr) and fr[i + 1][0] - t0 < 10 * B * (1 - TOL):
            bad.append(f"frame {i}: next start after {fr[i + 1][0] - t0} clocks (stop bit short)")
    return bad


def broken(samples, msgs, rng):
    """Damaged copies of the judged trace; each must FAIL."""
    fr = _frames(samples)
    t0 = fr[rng.randrange(len(fr))][0]
    flip = list(samples)
    k = rng.randrange(1, 9)                           # one data bit inverted
    for u in range(t0 + k * B, t0 + (k + 1) * B):
        flip[u] ^= 1
    cut = samples[:fr[-1][0] + 3 * B] + [1] * (len(samples) - fr[-1][0] - 3 * B)
    slow = [samples[int(u / 1.08)] for u in range(int(len(samples) * 1.08))]   # 8 % slow
    return [("one bit flipped", flip), ("last frame cut", cut), ("8 % slow", slow)]


def builtin_decode(samples):
    """Pipeline self-check only: mid-bit sampling, 8N1, LSB first."""
    out = []
    for t0, _ in _frames(samples):
        if t0 + 9 * B + B // 2 >= len(samples) or not samples[t0 + 9 * B + B // 2] & 1:
            continue
        out.append(f"{sum((samples[t0 + (k + 1) * B + B // 2] & 1) << k for k in range(8)):02X}")
    return out


# ---- hand-in side
def setup(bench):
    bench.clock(100)


def send(bench, msg):
    for byte in msg:
        while bench.tx_room(0) == 0:
            bench.clock(B)
        bench.push(0, byte)
        bench.clock(2)                   # a host write lands at the next clock edge


def finish(bench):
    while not bench.tx_empty(0):
        bench.clock(B)
    bench.clock(12 * B)
