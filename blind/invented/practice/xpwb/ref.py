"""PWB-X, the practice protocol: encoder, broken signals and first decoder."""
NAME, WIRES, IDLE, RATE_TOL = "PWB-X", ["DATA"], [0], 0.03
CORNERS = ["nominal", "fast", "slow"]


def messages(rng):
    out = [[0], [255] * 16, [0x80, 0x01]]
    while len(out) < 10:
        out.append([rng.randrange(256) for _ in range(rng.randint(1, 16))])
    rng.shuffle(out)
    return out


def payload_bits(msg):
    return 8 * len(msg)


def _wave(msgs, rng, r, start=2000, one=1000, gap=8500, lsb=False, jit=2):
    out = [0] * 2000

    def put(level, n):
        out.extend([level] * (round(n * r) + rng.randint(-jit, jit)))
    for m in msgs:
        put(1, start)
        for b in m:
            for i in (range(8) if lsb else range(7, -1, -1)):
                put(0, 500)
                put(1, one if b >> i & 1 else 500)
        put(0, gap)
    return out


def encode(msgs, rng, corner=None):
    r = {"nominal": 1.0, "fast": 1 - RATE_TOL, "slow": 1 + RATE_TOL}.get(corner) or 1 + rng.uniform(-RATE_TOL, RATE_TOL)
    return _wave(msgs, rng, r)


BROKEN = {"lsb_first": lambda m, rng: _wave(m, rng, 1, lsb=True),
          "short_gap": lambda m, rng: _wave(m, rng, 1, gap=5500),
          "slow_25pct": lambda m, rng: _wave(m, rng, 1.25)}


def decode(samples):
    runs, n = [], 0
    for i, v in enumerate(samples):
        n += 1
        if i + 1 == len(samples) or (samples[i + 1] ^ v) & 1:
            runs.append((v & 1, n))
            n = 0
    msgs, bits, problems = [], None, []
    if not runs or runs[0][0]:
        return [], ["does not begin low"]
    if runs[-1][0]:
        problems.append("ends high")

    def end():
        if bits is not None:
            if len(bits) % 8 or not 8 <= len(bits) <= 128:
                problems.append(f"{len(bits)} bits")
            else:
                msgs.append([int("".join(bits[i:i + 8]), 2) for i in range(0, len(bits), 8)])
    for level, n in runs[1:]:
        if level:
            kind = "S" if 1750 <= n <= 2250 else "0" if 400 <= n <= 600 else "1" if 900 <= n <= 1100 else "?"
            if kind == "?" or (kind == "S") != (bits is None):
                problems.append(f"pulse of {n}")
            if kind == "S":
                bits = []
            elif bits is not None:
                bits.append(kind)
        elif n >= 7500:
            end()
            bits = None
        elif not 400 <= n <= 600:
            problems.append(f"low of {n}")
    if bits is not None:
        problems.append("cut off")
    return msgs, problems
