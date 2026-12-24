"""Independent RMII (10 Mbit/s) transmit decoder and Ethernet frame check.

Written without the chip model or the host script: its only input is one
(TX_EN, TXD0, TXD1) sample per 50 MHz clock. Standard library only (no zlib:
the CRC-32 here is a bit-serial one, so it does not share code with the host).
"""

DIBIT_CLOCKS = 10
IFG_CLOCKS = 480            # 96 bit times at 10 Mbit/s = 9.6 us = 480 clocks


def crc32_bitwise(data):
    """IEEE 802.3 CRC-32, bit-serial, LSB of each byte first."""
    crc = 0xFFFFFFFF
    for byte in data:
        for i in range(8):
            bit = (byte >> i) & 1
            fb = (crc ^ bit) & 1
            crc >>= 1
            if fb:
                crc ^= 0xEDB88320
    return crc ^ 0xFFFFFFFF


def bursts(samples):
    """[(start, end)) clock ranges where TX_EN is high."""
    out, start = [], None
    for t, (en, _, _) in enumerate(samples):
        if en and start is None:
            start = t
        if not en and start is not None:
            out.append((start, t))
            start = None
    if start is not None:
        raise ValueError("trace ends inside a frame")
    return out


def decode_burst(samples, start, end):
    """Bytes of one TX_EN burst (preamble included). Raises on any RMII error."""
    n = end - start
    if n % DIBIT_CLOCKS:
        raise ValueError(f"TX_EN high for {n} clocks: not a multiple of 10")
    per_phase = []
    for phase in range(DIBIT_CLOCKS):       # "sampled every 10th cycle", any start
        per_phase.append([(samples[t][1], samples[t][2])
                          for t in range(start + phase, end, DIBIT_CLOCKS)])
    for phase in range(1, DIBIT_CLOCKS):
        if per_phase[phase] != per_phase[0]:
            raise ValueError(f"di-bits not stable for 10 clocks (phase {phase} differs)")
    dibits = per_phase[0]
    if len(dibits) % 4:
        raise ValueError(f"{len(dibits)} di-bits: not whole bytes")
    data = []
    for i in range(0, len(dibits), 4):
        b = 0
        for k, (d0, d1) in enumerate(dibits[i:i + 4]):
            b |= d0 << (2 * k) | d1 << (2 * k + 1)
        data.append(b)
    return bytes(data)


def check_frame(burst):
    """Check preamble, SFD, length and FCS; return the frame without preamble."""
    if burst[:7] != b"\x55" * 7:
        raise ValueError(f"bad preamble {burst[:7].hex()}")
    if burst[7] != 0xD5:
        raise ValueError(f"bad SFD {burst[7]:02x}")
    frame = burst[8:]
    if len(frame) < 64:
        raise ValueError(f"runt: {len(frame)} bytes (minimum 64 with FCS)")
    if len(frame) > 1518:
        raise ValueError(f"oversize: {len(frame)} bytes")
    want = crc32_bitwise(frame[:-4])
    got = int.from_bytes(frame[-4:], "little")
    if want != got:
        raise ValueError(f"FCS {got:08x}, computed {want:08x}")
    return frame


def decode_trace(samples):
    """All frames in a trace. Also checks the inter-frame gap."""
    bs = bursts(samples)
    frames = []
    for i, (s, e) in enumerate(bs):
        if i and s - bs[i - 1][1] < IFG_CLOCKS:
            raise ValueError(f"inter-frame gap {s - bs[i - 1][1]} clocks < {IFG_CLOCKS}")
        frames.append((s, e, check_frame(decode_burst(samples, s, e))))
    return frames
