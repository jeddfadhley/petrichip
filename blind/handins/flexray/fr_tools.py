"""Scratch tools (not used by handin.py): FlexRay CRCs, wire bytes and a
decoder of a pin-8 trace, written from TASK.md."""


def crc(bits, poly, width, init):
    r = init
    top = 1 << (width - 1)
    for b in bits:
        f = b ^ (1 if r & top else 0)
        r = (r << 1) & ((1 << width) - 1)
        if f:
            r ^= poly
    return r


def bits_of(v, n):
    return [v >> i & 1 for i in range(n - 1, -1, -1)]


def wire_bytes(m):
    """Every byte of the frame as it goes on the wire (header, data, CRC)."""
    L = len(m["data"])
    hb = [m["sync"], m["startup"]] + bits_of(m["id"], 11) + bits_of(L // 2, 7)
    hcrc = crc(hb, 0x385, 11, 0x01A)
    hdr = [0, m["ppi"], m["nfi"]] + hb + bits_of(hcrc, 11) + bits_of(m["cycle"], 6)
    allb = hdr + [b for d in m["data"] for b in bits_of(d, 8)]
    fcrc = crc(allb, 0x5D6DCB, 24, 0xFEDCBA)
    allb += bits_of(fcrc, 24)
    return [int("".join(map(str, allb[i:i + 8])), 2) for i in range(0, len(allb), 8)]


def read_trace(path, pin=8):
    out = []
    for line in open(path):
        c, v = line.split()
        lv = int(v, 16) >> pin & 1
        if not out or out[-1][1] != lv:
            out.append((int(c), lv))
    return out


def decode(edges, B=5):
    """edges: [(clock, level)] of TxD, level changes only. Each bit is sampled
    in its middle, counted from the TSS falling edge; every edge inside a
    frame must fall on the 5-clock grid."""
    def lvl(t):
        v = edges[0][1] if edges else 1
        for c, l in edges:
            if c > t:
                break
            v = l
        return v

    frames, probs = [], []
    if lvl(0) != 1:
        probs.append("line not high at clock 0")
    high_since = 0
    i = 0
    while i < len(edges):
        t0, l = edges[i]
        if l != 0:
            i += 1
            continue
        bit = lambda k: lvl(t0 + k * B + B // 2)          # noqa: E731
        err = []
        tss = 0
        while bit(tss) == 0:
            tss += 1
        if not 3 <= tss <= 15:
            err.append(f"TSS {tss} bits")
        p = tss
        if bit(p) != 1:
            err.append("FSS")
        p += 1
        by = []
        while True:
            if bit(p) == 1 and bit(p + 1) == 0:
                v = 0
                for k in range(8):
                    v = v << 1 | bit(p + 2 + k)
                by.append(v)
                p += 10
            elif bit(p) == 0 and bit(p + 1) == 1:
                p += 2
                break
            else:
                err.append(f"no BSS/FES at bit {p}")
                break
        dts = 0
        while bit(p + dts) == 0 and dts < 100:
            dts += 1
        if dts:
            p += dts
            p += 1                                   # the DTS HIGH bit
        tend = t0 + p * B
        for c2, _ in edges:
            if t0 < c2 < tend and (c2 - t0) % B:
                err.append(f"edge off grid at +{c2 - t0}")
        frames.append(dict(t0=t0, tss=tss, bytes=by, dts=dts,
                           idle_bits=(t0 - high_since) / B, err=err))
        high_since = tend            # HIGH after the FES / DTS HIGH bit
        while i < len(edges) and edges[i][0] < tend:
            i += 1
    return frames, probs


def check(frames, msgs):
    ok = len(frames) == len(msgs)
    if not ok:
        print(f"{len(frames)} frames for {len(msgs)} messages")
    for k, (f, m) in enumerate(zip(frames, msgs)):
        e = list(f["err"])
        exp = wire_bytes(m)
        if f["bytes"] != exp:
            e.append(f"bytes {f['bytes']} != {exp}")
        if m["dynamic"] and not 1 <= f["dts"] <= 60:
            e.append(f"DTS {f['dts']}")
        if not m["dynamic"] and f["dts"]:
            e.append("DTS on a static frame")
        if f["idle_bits"] < 11:
            e.append(f"idle {f['idle_bits']} bits")
        print(f"frame {k}: t0={f['t0']} TSS={f['tss']} DTS={f['dts']} "
              f"idle before={f['idle_bits']:.1f} bits  {'OK' if not e else e}")
        ok = ok and not e
    return ok
