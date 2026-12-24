"""MODEL-ONLY: run rmii_tx.pn on the Python model with a host that is limited
to the real SPI rate (SCK = clk/8), decode the pins with rmii_decode.py.

Usage: python3 notes/ethernet-proto/run_rmii_tx.py     (from the repo root)
"""
import os
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "sw"))
sys.path.insert(0, HERE)

from petri import Model, asm, regmap          # noqa: E402
from petri.config import FEAT_SAFE            # noqa: E402
import rmii_decode                            # noqa: E402

CFG = FEAT_SAFE                 # P32 R40 T24 C8 K4 D4, lean, all features
SCK_DIV = 8                     # SPEC 1.4: SCK at most clk/8
CS_GAP = 16                     # clocks CS_N stays high between commands (assumed)
TXD0, TXD1, TXEN = 8, 9, 10


def spi_write_times(t0, nwords):
    """Clock at which each 16-bit word of one write burst has fully arrived:
    8 command bits, then 16 bits per word, 8 clocks per bit. Returns the list
    of landing clocks and the clock at which the next command may start."""
    lands = [t0 + (8 + 16 * (k + 1)) * SCK_DIV for k in range(nwords)]
    return lands, lands[-1] + CS_GAP


def build_frame(src, ethertype, payload4):
    assert len(src) == 6 and len(payload4) == 4
    body = b"\xff" * 6 + src + ethertype.to_bytes(2, "big") + payload4 + bytes(42)
    assert len(body) == 60
    return body + zlib.crc32(body).to_bytes(4, "little")


def lanes(wire_bytes):
    """Split wire bytes (even count) into lane 0 (even bits) and lane 1 (odd
    bits) FIFO bytes, LSB first: two wire bytes per FIFO byte."""
    out = ([], [])
    for i in range(0, len(wire_bytes), 2):
        for lane in (0, 1):
            v = 0
            for j, wb in enumerate(wire_bytes[i:i + 2]):
                for k in range(4):
                    v |= ((wb >> (2 * k + lane)) & 1) << (4 * j + k)
            out[lane].append(v)
    return out


def host_schedule(t, frame, rm, go_place):
    """Register writes [(clock, addr, value)] that queue one frame and start it."""
    ev = []
    a0, a1 = lanes(frame[6:14])                       # source + EtherType
    b0, b1 = lanes(frame[14:18] + frame[60:64])       # payload, then FCS
    for ch, data in enumerate((a0, a1, b0, b1)):
        assert len(data) == 4
        lands, t = spi_write_times(t, len(data))
        ev += [(tl, rm["CHAN"] + 2 * ch + 1, v) for tl, v in zip(lands, data)]
    lands, t = spi_write_times(t, 1)
    ev.append((lands[0], rm["TOKEN_SET"] + go_place // 16, 1 << (go_place % 16)))
    return ev, t


def stream_limit(fifo_depth, burst):
    """Wire bytes a two-lane net could send if the host streamed into the two
    lane FIFOs at full SPI speed while the net drains them (no fixed fields).
    FIFOs start full; each lane pops one FIFO byte (two wire bytes) every 80
    clocks; the host writes `burst`-word commands to the lanes in turn."""
    fill = [fifo_depth, fifo_depth]
    t, popped, lane = 0, 0, 0
    lands, nxt = [], 0
    while True:
        if not lands and t >= nxt:
            ls, nxt = spi_write_times(t, burst)
            lands = [(x, lane) for x in ls]
            lane ^= 1
        while lands and lands[0][0] <= t:
            _, ln = lands.pop(0)
            fill[ln] = min(fifo_depth, fill[ln] + 1)
        if t % 80 == 0:
            if min(fill) == 0:
                return popped * 2          # wire bytes sent before the underrun
            fill = [f - 1 for f in fill]
            popped += 1
        t += 1


def main():
    text = open(os.path.join(HERE, "rmii_tx.pn")).read()
    a = asm.assemble_full(text, CFG)
    places = a.symbols["places"]
    rows = [r for r in a.symbols["rows"] if r]
    delayed = sum(1 for ln in text.splitlines() if "->" in ln and " after " in ln)
    print(f"net: {sum(1 for p in places if p)} places, {len(rows)} rows "
          f"({delayed} with a delay), "
          f"4 counters, 4 channels on {CFG.name} "
          f"(P{CFG.places} R{CFG.rows} T{CFG.timed})")

    rm = regmap(CFG)
    m = Model(CFG)
    m.load(a.words)
    go = places.index("rmii_tx.GO") if "rmii_tx.GO" in places else places.index("GO")

    frames = [build_frame(bytes.fromhex("020000000001"), 0x88B5, b"PN#1"),
              build_frame(bytes.fromhex("020000000001"), 0x88B5, b"PN#2")]
    samples, faults = [], 0
    ev, t_next = host_schedule(0, frames[0], rm, go)
    sent, t, last_en = 1, 0, 0
    limit = 40000
    while t < limit:
        for e in [e for e in ev if e[0] == t]:
            m.reg_write(e[1], e[2])
        r = m.step(0)
        en = r.pins_out >> TXEN & 1
        samples.append((en, r.pins_out >> TXD0 & 1, r.pins_out >> TXD1 & 1))
        faults |= r.faults
        if last_en and not en:                      # frame ended: queue the next
            if sent < len(frames):
                ev, t_next = host_schedule(t + 1, frames[sent], rm, go)
                sent += 1
            else:
                limit = t + 600
        last_en = en
        t += 1

    got = rmii_decode.decode_trace(samples)
    assert faults == 0, f"faults {faults}"
    assert not any(c.overrun for c in m.chans)
    assert len(got) == len(frames), len(got)
    for (s, e, f), want in zip(got, frames):
        assert f == want, (f.hex(), want.hex())
        assert e - s == 72 * 40
        print(f"frame at clock {s}..{e} ({(e - s) * 0.02:.1f} us): {len(f)} bytes, "
              f"FCS ok, payload {f[14:18]!r}")
    gap = got[1][0] - got[0][1]
    period = got[1][0] - got[0][0]
    print(f"gap between frames {gap} clocks ({gap * 0.02:.1f} us, minimum 9.6 us); "
          f"period {period} clocks = {50e6 / period:.0f} frames/s")
    print(f"host bytes per frame: 16 of 64 "
          f"(the net makes preamble, destination and padding)")

    # negative checks: the decoder must reject a corrupted trace
    bad = list(samples)
    s0 = got[0][0]
    en, d0, d1 = bad[s0 + 8 * 40 + 500]
    bad[s0 + 8 * 40 + 500] = (en, d0 ^ 1, d1)
    try:
        rmii_decode.decode_trace(bad)
        raise SystemExit("decoder accepted a one-clock glitch")
    except ValueError as ex:
        print("decoder rejects a one-clock glitch:", ex)
    bad = list(samples)
    for k in range(10):                             # flip one whole di-bit
        en, d0, d1 = bad[s0 + 8 * 40 + 500 + k]
        bad[s0 + 8 * 40 + 500 + k] = (en, d0 ^ 1, d1)
    try:
        rmii_decode.decode_trace(bad)
        raise SystemExit("decoder accepted a flipped di-bit")
    except ValueError as ex:
        print("decoder rejects a flipped di-bit:", ex)

    for depth in (4, 8, 16, 32):
        best = max(stream_limit(depth, b) for b in (1, 2, 4, 8))
        print(f"streaming instead (no fixed fields), two lane FIFOs of depth {depth}: "
              f"underrun after {best} wire bytes (a frame needs 64)")


if __name__ == "__main__":
    main()
