"""PWB-X, the practice protocol: a second decoder, working from the edges."""
WIRES = ["DATA"]


def decode(samples):
    w = bytes(s & 1 for s in samples)
    if not w or w[0] or w[-1]:
        return [], ["the capture must begin and end low"]
    pulses, at = [], 0
    while True:
        up = w.find(1, at)
        if up < 0:
            break
        at = w.index(0, up)
        pulses.append((up, at))
    out, frame = [], []
    for k, (up, down) in enumerate(pulses):
        after = (pulses[k + 1][0] if k + 1 < len(pulses) else len(w)) - down
        frame.append(down - up)
        if 400 <= after <= 600:
            continue
        if after < 7500:
            return out, [f"@{down}: low for {after}"]
        head, *body = frame
        frame = []
        if abs(head - 2000) > 250:
            return out, [f"@{up}: the frame has no start pulse"]
        bits = [0 if abs(n - 500) <= 100 else 1 if abs(n - 1000) <= 100 else None for n in body]
        if None in bits or len(bits) % 8 or not 1 <= len(bits) // 8 <= 16:
            return out, [f"@{down}: bad bits {body[:4]}..., {len(bits)} of them"]
        out.append([sum(b << 7 - j for j, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits), 8)])
    return out, []
