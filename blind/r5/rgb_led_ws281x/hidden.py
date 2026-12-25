"""Round 5 hidden test for rgb_led_ws281x (WS2812B single-wire LED string).

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: Worldsemi WS2812B datasheet ("Intelligent control LED integrated light
source", the 800 kbit/s version with T0H 0.4 us / T1H 0.8 us, as hosted at
https://cdn-shop.adafruit.com/datasheets/WS2812B.pdf), sections
"Data transfer time", "Sequence chart", "Cascade method",
"Data transmission method" and "Composition of 24bit data".

One message = one frame for a string of LEDs: a list of [r, g, b] pixels,
sent as 24 bits per pixel (G7..G0 R7..R0 B7..B0, MSB first), followed by a
RESET (line low above 50 us) that latches the frame.

Clock: 50 MHz, one sample per clock (20 ns per sample).
Trace bit 8 = uo_out[0] = DIN of the first LED.
"""

DECODER = "rgb_led_ws281x"
CHANNELS = {"din": 8}
OPTIONS = {"wireorder": "GRB", "textorder": "RGB[W]"}   # WS2812B: GRB on the wire
STACK = ()
ANNOTATION = "rgb"        # one "#rrggbb" text per pixel: all 24 payload bits
SAMPLERATE = 50e6
NS = 1e9 / SAMPLERATE     # 20 ns per clock

N_MESSAGES = 12
MAX_PIXELS = 64

# Longest correct trace: every bit at the slowest legal bit time
# (TH+TL max 1.55 us = 78 clocks, see limits), a generous 300 us reset
# (15000 clocks) after every frame, all 12 frames of 64 pixels:
# 12 * (64*24*78 + 15000) = 1.62 M clocks. x3 for host/start-up slack.
MAX_CLOCKS = 5_000_000
TAIL_CLOCKS = 10_000      # 200 us idle low: the decoder closes a frame after 50 us low

_PIN = 1 << CHANNELS["din"]
BIT = 8

# --- spec numbers (WS2812B datasheet, "Data transfer time" table), in ns ---
T0H = (400 - 150, 400 + 150)     # 0 code, high time 0.4 us +-150 ns
T1H = (800 - 150, 800 + 150)     # 1 code, high time 0.8 us +-150 ns
T0L = (850 - 150, 850 + 150)     # 0 code, low time 0.85 us +-150 ns
T1L = (450 - 150, 450 + 150)     # 1 code, low time 0.45 us +-150 ns
RES_NS = 50_000                  # RES: low voltage time "above 50 us"

# known-good waveform constants (clocks)
G_T0H, G_T0L = 20, 43            # 400 ns / 860 ns  (1.26 us)
G_T1H, G_T1L = 40, 23            # 800 ns / 460 ns  (1.26 us)
G_RES = 3000                     # 60 us


def _pixel(rng, kind):
    if kind == "rand":
        return [rng.randrange(256) for _ in range(3)]
    specials = [0x00, 0xFF, 0x80, 0x01, 0x55, 0xAA, 0x7F, 0xFE]
    return [rng.choice(specials) for _ in range(3)]


def messages(rng):
    """N_MESSAGES frames; each a list of 1..64 pixels [r, g, b], 0..255."""
    sizes = [1, MAX_PIXELS, 2, 3] + [rng.randint(1, MAX_PIXELS) for _ in range(N_MESSAGES - 4)]
    rng.shuffle(sizes)
    msgs = []
    for n in sizes:
        px = [_pixel(rng, rng.choice(["rand", "rand", "special"])) for _ in range(n)]
        msgs.append(px)
    # extremes and colour-order / bit-order witnesses, always present
    fixed = [[0, 0, 0], [255, 255, 255], [255, 0, 0], [0, 255, 0], [0, 0, 255],
             [0x80, 0x01, 0x00], [0x01, 0x80, 0xFE], [0x12, 0x34, 0x56]]
    big = max(range(len(msgs)), key=lambda i: len(msgs[i]))
    for k, p in enumerate(fixed):
        msgs[big][rng.randrange(len(msgs[big]))] = list(p)
    one = min(range(len(msgs)), key=lambda i: len(msgs[i]))
    msgs[one][-1] = [0xFF, 0xFF, 0xFF]          # a single pixel ending in a 1 bit
    return msgs


def payload_bits(msg):
    """24 bits per pixel (8 each for R, G, B)."""
    return 24 * len(msg)


def expected(msgs):
    return ["#{:02x}{:02x}{:02x}".format(r, g, b) for m in msgs for r, g, b in m]


def _bits(msg, order="grb", msb=True):
    out = []
    for r, g, b in msg:
        comp = {"r": r, "g": g, "b": b}
        for c in order:
            v = comp[c]
            seq = range(7, -1, -1) if msb else range(8)
            out += [(v >> i) & 1 for i in seq]
    return out


def _runs(samples):
    """[(level, length), ...] of the DIN bit."""
    runs = []
    prev, n = None, 0
    for s in samples:
        v = (s >> BIT) & 1
        if v == prev:
            n += 1
        else:
            if prev is not None:
                runs.append((prev, n))
            prev, n = v, 1
    if prev is not None:
        runs.append((prev, n))
    return runs


def _ns(n):
    return n * NS


def limits(samples, msgs):
    """WS2812B transmitter timing, from the datasheet:
    - "Data transfer time" table: T0H 0.4 us, T1H 0.8 us, T0L 0.85 us,
      T1L 0.45 us, each +-150 ns; RES low "above 50 us".
    - "Sequence chart" / "Data transmission method": a frame is the 24-bit
      codes back to back; a RESET (low > 50 us) ends it. So inside a frame
      no low may exceed the longest legal TL (1.0 us); any low that is not
      a bit's TL must be a RESET (> 50 us).
    - "Composition of 24bit data" / "Cascade method": 24 bits per LED, so a
      frame for a message of n pixels has exactly 24*n bits; one frame per
      message, each latched by a RESET (also after the last one)."""
    probs = []
    runs = _runs(samples)
    if not runs:
        return ["empty trace"]
    if runs[0][0] != 0:
        probs.append("DIN does not start low (idle level is low, 'Sequence chart')")
    frames, cur = [], []
    i = 0 if runs[0][0] == 1 else 1
    end_low = None
    while i < len(runs):
        lvl, th = runs[i]
        assert lvl == 1
        tl = runs[i + 1][1] if i + 1 < len(runs) else 0
        last_run = i + 2 >= len(runs)
        if _ns(tl) > RES_NS:
            cur.append((th, None))
            frames.append(cur)
            cur = []
            if last_run:
                end_low = tl
        elif last_run:
            cur.append((th, None))
            frames.append(cur)
            cur = []
            end_low = tl
        else:
            cur.append((th, tl))
            if _ns(tl) > T0L[1]:
                probs.append(f"low of {_ns(tl) / 1000:.2f} us inside a frame at clock "
                             f"{sum(n for _, n in runs[:i + 1])}: longer than TL max 1.0 us, "
                             f"not a RESET (> 50 us) ('Data transfer time')")
        i += 2
    if end_low is None or _ns(end_low) <= RES_NS:
        probs.append("last frame not followed by a RESET low above 50 us ('Data transfer time')")
    if len(frames) != len(msgs):
        probs.append(f"{len(frames)} frames separated by RESET, want {len(msgs)} (one per message)")
        return probs[:8]
    for k, (fr, m) in enumerate(zip(frames, msgs)):
        want = _bits(m)
        if len(fr) != len(want):
            probs.append(f"frame #{k}: {len(fr)} bits, want {len(want)} (24 per pixel)")
            continue
        for j, ((th, tl), v) in enumerate(zip(fr, want)):
            hr, lr = (T1H, T1L) if v else (T0H, T0L)
            name = "T1" if v else "T0"
            if not hr[0] <= _ns(th) <= hr[1]:
                probs.append(f"frame #{k} bit {j}: {name}H {_ns(th):.0f} ns, "
                             f"spec {hr[0]}..{hr[1]} ns ('Data transfer time')")
            if tl is not None and not lr[0] <= _ns(tl) <= lr[1]:
                probs.append(f"frame #{k} bit {j}: {name}L {_ns(tl):.0f} ns, "
                             f"spec {lr[0]}..{lr[1]} ns ('Data transfer time')")
            if len(probs) > 8:
                return probs
    return probs


def _wave(msgs, t0=(G_T0H, G_T0L), t1=(G_T1H, G_T1L), res=G_RES,
          order="grb", msb=True, pixel_gap=0):
    out = [0] * G_RES
    for m in msgs:
        bits = _bits(m, order, msb)
        for j, v in enumerate(bits):
            h, l = t1 if v else t0
            out += [_PIN] * h + [0] * l
            if pixel_gap and j % 24 == 23 and j != len(bits) - 1:
                out += [0] * pixel_gap
        out += [0] * res
    return out


def synth(msgs):
    """GRB, MSB first, 400/860 ns and 800/460 ns codes, 60 us RESET."""
    return _wave(msgs)


def _rgb_order(msgs):       # colours sent R,G,B as written instead of the WS2812B's G,R,B
    return _wave(msgs, order="rgb")


def _lsb_first(msgs):       # each colour byte sent LSB first
    return _wave(msgs, msb=False)


def _short_reset(msgs):     # 20 us between frames: below the 50 us RESET
    out = _wave(msgs, res=1000)
    return out + [0] * G_RES


def _pixel_stall(msgs):     # 3 us pause between pixels (host/FIFO underrun)
    return _wave(msgs, pixel_gap=150)


def _ws2811_slow(msgs):     # WS2811 400 kHz timing (0.5/2.0 and 1.2/1.3 us)
    return _wave(msgs, t0=(25, 100), t1=(60, 65))


def _t0h_long(msgs):        # 0 code high 600 ns (T0H max 550 ns), still decodes as 0
    return _wave(msgs, t0=(30, 37))


BROKEN = {
    "rgb_order": _rgb_order,
    "lsb_first": _lsb_first,
    "short_reset": _short_reset,
    "pixel_stall": _pixel_stall,
    "ws2811_slow": _ws2811_slow,
    "t0h_long": _t0h_long,
}
