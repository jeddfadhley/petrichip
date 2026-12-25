"""Round 5 hidden test for cec (HDMI-CEC, sigrok decoder "cec").

Written by the examiner before any firmware for this protocol exists. The
programmer never sees this file.

Spec: HDMI Specification 1.4b, Supplement 1 "Consumer Electronics Control
(CEC)" (CEC 1.4). Sections used (numbering as in CEC 1.4):
  CEC 5.2.1  start bit timing   (low 3.7 +-0.2 ms, total 4.5 +-0.2 ms)
  CEC 5.2.2  data bit timing    ("0": low 1.5 +-0.2 ms, "1": low 0.6 +-0.2 ms,
                                 bit period 2.4 ms nominal, 2.05 .. 2.75 ms)
  CEC 6      frame description  (start bit, header block, data blocks; a block
                                 is 8 bits MSB first + EOM + ACK; at most 16
                                 blocks; header = initiator nibble, destination
                                 nibble)
  CEC 6.1.2/6.1.3 EOM and ACK   (EOM = 1 only on the last block; the initiator
                                 sends ACK as a "1"; a follower acknowledges a
                                 directly addressed block by pulling it to a
                                 "0"; for broadcast, a "1" means accepted)
  CEC 9.1    signal free time   (present initiator, next frame: >= 7 bit
                                 periods; new initiator: >= 5 bit periods)
  CEC 15/17  opcodes (only to pick realistic opcodes and operand counts)

Clock: 50 MHz, one sample per clock. The CEC line is open drain with a
pull-up and is also driven by the follower (ACK), so it is on uio pin 0.
"""

import math

DECODER = "cec"
CHANNELS = {"cec": 0}
OPTIONS = {}             # the decoder has no options
STACK = ()
ANNOTATION = "section"   # header names + opcode name + all operands + ACK result
SAMPLERATE = 50e6

N_MESSAGES = 10

CLK_PER_MS = SAMPLERATE / 1000.0


def _c(ms):
    return int(round(ms * CLK_PER_MS))


# ---- spec numbers (CEC 5.2.1, 5.2.2, 9.1), milliseconds -------------------
START_LOW, START_TOTAL = 3.7, 4.5
START_LOW_MIN, START_LOW_MAX = 3.5, 3.9
START_TOTAL_MIN, START_TOTAL_MAX = 4.3, 4.7
BIT_TOTAL = 2.4
BIT_TOTAL_MIN, BIT_TOTAL_MAX = 2.05, 2.75
ONE_LOW, ZERO_LOW = 0.6, 1.5
SFT_NEXT_FRAME = 7       # bit periods, present initiator sends its next frame
SFT_NEW_INITIATOR = 5    # bit periods, before the first frame of the trace

# ---- trace length ----------------------------------------------------------
MAX_OPS_RANDOM = 6
# worst-case blocks of one message set (see messages()):
#   poll 1, broadcast from Unregistered 1+1+3, long 1+1+14, opcode-only 2,
#   feature abort 1+1+2, broadcast standby 2, 4 random of at most 1+1+6
_MAX_BLOCKS = 1 + 5 + 16 + 2 + 4 + 2 + 4 * (2 + MAX_OPS_RANDOM)
_WORST_MS = (SFT_NEW_INITIATOR * BIT_TOTAL
             + N_MESSAGES * (START_TOTAL_MAX + BIT_TOTAL_MAX + SFT_NEXT_FRAME * BIT_TOTAL)
             + _MAX_BLOCKS * 10 * BIT_TOTAL_MAX)
MAX_CLOCKS = int(2 * _WORST_MS * CLK_PER_MS)          # >= 2x margin
# the decoder closes a frame 4.1 ms after the last ACK bit's rising edge;
# 30 ms also covers a last block still in flight when finish() returns
TAIL_CLOCKS = _c(30.0)

# ---- names the decoder prints (CEC 10: logical addresses) ------------------
_ADDR = ['TV', 'Recording_1', 'Recording_2', 'Tuner_1', 'Playback_1', 'AudioSystem',
         'Tuner2', 'Tuner3', 'Playback_2', 'Recording_3', 'Tuner_4', 'Playback_3',
         'Backup_1', 'Backup_2', 'FreeUse']

# CEC opcodes (CEC 15 / 17), with a realistic operand count range
_OPS = {
    0x00: ('FEATURE_ABORT', 2, 2),
    0x04: ('IMAGE_VIEW_ON', 0, 0),
    0x0D: ('TEXT_VIEW_ON', 0, 0),
    0x1A: ('GIVE_DECK_STATUS', 1, 1),
    0x32: ('SET_MENU_LANGUAGE', 3, 3),
    0x36: ('STANDBY', 0, 0),
    0x44: ('USER_CONTROL_PRESSED', 1, 1),
    0x45: ('USER_CONTROL_RELEASE', 0, 0),
    0x47: ('SET_OSD_NAME', 1, 14),
    0x64: ('SET_OSD_STRING', 1, 14),
    0x7A: ('REPORT_AUDIO_STATUS', 1, 1),
    0x80: ('ROUTING_CHANGE', 4, 4),
    0x82: ('ACTIVE_SOURCE', 2, 2),
    0x84: ('REPORT_PHYSICAL_ADDRESS', 3, 3),
    0x87: ('DEVICE_VENDOR_ID', 3, 3),
    0x89: ('VENDOR_COMMAND', 1, 14),
    0x8A: ('VENDOR_REMOTE_BUTTON_DOWN', 1, 14),
    0x8F: ('GIVE_DEVICE_POWER_STATUS', 0, 0),
    0x90: ('REPORT_POWER_STATUS', 1, 1),
    0x9E: ('CEC_VERSION', 1, 1),
    0xA0: ('VENDOR_COMMAND_WITH_ID', 4, 14),
    0xFF: ('ABORT', 0, 0),
}


def _operand(rng):
    r = rng.random()
    if r < 0.15:
        return 0x00
    if r < 0.30:
        return 0xFF
    return rng.randrange(256)


def _msg(src, dst, opcode=None, ops=()):
    data = [] if opcode is None else [opcode] + list(ops)
    return {"src": src, "dst": dst, "data": data}


def _directed(rng, avoid=None):
    src = rng.randrange(16)
    dst = rng.choice([d for d in range(15) if d != src])
    return src, dst


def messages(rng):
    """One message = {"src": 0..15, "dst": 0..15, "data": [opcode, operands...]}
    (data empty: a polling message). JSON-able, drawn from rng only."""
    m = []
    # polling message (header only), directly addressed
    s = rng.randrange(15)
    m.append(_msg(s, rng.choice([d for d in range(15) if d != s])))
    # broadcast from an unregistered device (initiator 15, destination 15)
    m.append(_msg(15, 15, 0x84, [_operand(rng) for _ in range(3)]))
    # longest frame: 16 blocks (opcode + 14 operands), directly addressed
    s, d = _directed(rng)
    op = rng.choice([0x47, 0x64, 0x89, 0x8A, 0xA0])
    m.append(_msg(s, d, op, [0xFF, 0x00] + [_operand(rng) for _ in range(12)]))
    # opcode only, directly addressed
    s, d = _directed(rng)
    m.append(_msg(s, d, rng.choice([0x04, 0x0D, 0x45, 0x8F, 0xFF])))
    # feature abort (opcode 0x00), to the highest addresses
    m.append(_msg(14, rng.choice([0, 13]), 0x00, [_operand(rng), rng.randrange(6)]))
    # broadcast, opcode only, from the TV
    m.append(_msg(0, 15, 0x36))
    # random ones
    for _ in range(N_MESSAGES - len(m)):
        src = rng.randrange(16)
        dst = rng.choice([d for d in range(16) if d != src])
        op = rng.choice(sorted(_OPS))
        name, lo, hi = _OPS[op]
        n = rng.randint(lo, min(hi, MAX_OPS_RANDOM))
        m.append(_msg(src, dst, op, [_operand(rng) for _ in range(n)]))
    rng.shuffle(m)
    return m


def payload_bits(msg):
    """4 bits initiator + 4 bits destination + 8 per opcode/operand byte."""
    return 8 + 8 * len(msg["data"])


def expected(msgs):
    out = []
    for msg in msgs:
        src = 'Unregistered' if msg["src"] == 15 else _ADDR[msg["src"]]
        dst = 'Broadcast' if msg["dst"] == 15 else _ADDR[msg["dst"]]
        s = 'HDR: ' + src + ', ' + dst
        data = msg["data"]
        if not data:
            s += ' | OPC: PING'
        else:
            s += ' | OPC: ' + _OPS[data[0]][0]
            if len(data) > 1:
                s += ' | OPS: ' + ', '.join('0x{:02x}'.format(b) for b in data[1:])
        s += ' | R: ACK'
        out.append(s)
    return out


# ---- limits -----------------------------------------------------------------

def _pulses(samples):
    """[(fall, rise)] of every low pulse on the CEC line (rise = len if none)."""
    pulses = []
    prev = 1
    fall = None
    for i, v in enumerate(samples):
        b = v & 1
        if b != prev:
            if b == 0:
                fall = i
            elif fall is not None:
                pulses.append((fall, i))
                fall = None
            prev = b
    if fall is not None:
        pulses.append((fall, len(samples)))
    return pulses


def limits(samples, msgs):
    problems = []
    ms = lambda n: n / CLK_PER_MS
    pulses = _pulses(samples)
    in_frame = False
    nbit = 0
    eom = 0
    last_ack_fall = None          # falling edge of the last bit of the previous frame
    for k, (f, r) in enumerate(pulses):
        low = ms(r - f)
        period = ms(pulses[k + 1][0] - f) if k + 1 < len(pulses) else None
        if low >= 2.75:           # a start bit (longer than any data bit)
            if in_frame:
                # CEC 6.1.2: EOM = 1 on the last block of every frame
                problems.append(f"frame at {ms(f):.3f} ms starts before the previous "
                                f"frame ended with EOM=1")
            # CEC 9.1 signal free time, counted from the end of the last bit
            # period of the previous frame (its falling edge + 2.4 ms nominal),
            # or from the start of the trace for the first frame
            if last_ack_fall is None:
                free, need = ms(f), SFT_NEW_INITIATOR * BIT_TOTAL
            else:
                free, need = ms(f - last_ack_fall) - BIT_TOTAL, SFT_NEXT_FRAME * BIT_TOTAL
            if free < need - 1e-9:
                problems.append(f"signal free time {free:.3f} ms before the start bit at "
                                f"{ms(f):.3f} ms, need >= {need:.1f} ms (CEC 9.1)")
            # CEC 5.2.1 start bit total period 4.5 +-0.2 ms (the decoder only
            # checks its low time)
            if period is None:
                problems.append(f"start bit at {ms(f):.3f} ms is not followed by a bit")
            elif not (START_TOTAL_MIN <= period <= START_TOTAL_MAX):
                problems.append(f"start bit at {ms(f):.3f} ms: period {period:.3f} ms, "
                                f"need 4.3 .. 4.7 ms (CEC 5.2.1)")
            in_frame, nbit, eom = True, 0, 0
            continue
        if not in_frame:
            continue              # the decoder reports stray bits itself
        pos = nbit % 10
        nbit += 1
        if pos == 8:
            eom = 1 if low < 1.05 else 0
        elif pos == 9:            # ACK bit: ends the frame if EOM was 1
            if eom:
                in_frame = False
                last_ack_fall = f
            # CEC 5.2.2 bit period 2.05 .. 2.75 ms: the decoder checks only
            # the minimum of an ACK bit's period, so check the maximum here
            elif period is not None and period > BIT_TOTAL_MAX + 1e-9:
                problems.append(f"ACK bit at {ms(f):.3f} ms: period {period:.3f} ms, "
                                f"need <= 2.75 ms (CEC 5.2.2)")
    if in_frame:
        problems.append("the last frame does not end with EOM=1 and its ACK bit (CEC 6.1.2)")
    return problems


# ---- synth --------------------------------------------------------------------

def _bits(byte, lsb_first=False):
    order = range(8) if lsb_first else range(7, -1, -1)
    return [(byte >> i) & 1 for i in order]


def _wave(msgs, start_total=START_TOTAL, gap_bits=SFT_NEXT_FRAME + 0.5,
          first_idle_bits=SFT_NEW_INITIATOR + 1, lsb_first=False, ack_as_zero=False,
          ack_high_after_release=None, eom_last=True, follower=True):
    """Runs of (level, clocks) for the CEC line as the initiator plus the
    acknowledging follower put it on the wire, expanded to samples."""
    runs = [(1, _c(first_idle_bits * BIT_TOTAL))]
    period = _c(BIT_TOTAL)
    for i, msg in enumerate(msgs):
        runs.append((0, _c(START_LOW)))
        runs.append((1, _c(start_total) - _c(START_LOW)))
        blocks = [(msg["src"] << 4) | msg["dst"]] + list(msg["data"])
        directed = msg["dst"] != 15 and follower
        for j, byte in enumerate(blocks):
            last = j == len(blocks) - 1
            bits = _bits(byte, lsb_first) + [1 if (last and eom_last) else 0]
            for b in bits:
                lo = _c(ONE_LOW if b else ZERO_LOW)
                runs += [(0, lo), (1, period - lo)]
            # ACK bit: the initiator sends a "1"; a follower of a directly
            # addressed frame stretches it to a "0" (1.5 ms)
            lo = _c(ZERO_LOW if (ack_as_zero or directed) else ONE_LOW)
            if last:
                runs += [(0, lo), (1, period - lo + _c(gap_bits * BIT_TOTAL))]
            elif ack_high_after_release is not None:
                runs += [(0, lo), (1, _c(ack_high_after_release))]
            else:
                runs += [(0, lo), (1, period - lo)]
    runs.append((1, _c(10.0)))
    out = []
    for level, n in runs:
        out.extend([level] * n)
    return out


def synth(msgs):
    return _wave(msgs)


# ---- broken controls -----------------------------------------------------------

def _start_bit_short(msgs):
    # start bit high part 0.5 ms instead of 0.8 ms: period 4.2 ms (< 4.3 ms)
    return _wave(msgs, start_total=4.2)


def _gap_retry_time(msgs):
    # frames sent after the retry signal free time (3 bit periods) instead
    # of the next-frame time (7 bit periods)
    return _wave(msgs, gap_bits=3.0)


def _lsb_first(msgs):
    # bytes sent least significant bit first
    return _wave(msgs, lsb_first=True)


def _ack_driven_zero(msgs):
    # the initiator drives its ACK bit as a "0": every broadcast reads NACK
    return _wave(msgs, ack_as_zero=True)


def _ack_bit_stretched(msgs):
    # the initiator waits for the follower to release the ACK bit and then
    # adds a full 1.8 ms high time: ACK bit period 3.3 ms (> 2.75 ms)
    return _wave(msgs, ack_high_after_release=1.8)


BROKEN = {
    "start_bit_short": _start_bit_short,
    "gap_retry_time": _gap_retry_time,
    "lsb_first": _lsb_first,
    "ack_driven_zero": _ack_driven_zero,
    "ack_bit_stretched": _ack_bit_stretched,
}


# ---- the other side: followers that acknowledge --------------------------------

class CecFollower:
    """Every logical address 0..14 has a device that acknowledges every block
    of a directly addressed frame (CEC 6.1.3): on the falling edge of the
    ACK bit it pulls the line low until 1.5 ms after that edge. Broadcast
    frames (destination 15) are accepted by everyone: nobody pulls the ACK
    bit. Bits are classified by their low time (CEC 5.2.1, 5.2.2)."""

    ACK_LOW = _c(ZERO_LOW)
    ONE_MAX = _c(1.05)            # nominal sample point of a data bit
    START_MIN = _c(2.75)

    def __init__(self):
        self.t = 0
        self.prev = 1
        self.fall = None
        self.pull_until = 0
        self.in_frame = False
        self.nbit = 0
        self.header = 0
        self.eom = 0

    def step(self, wires):
        t = self.t
        self.t += 1
        line = wires & 1
        pulling = t < self.pull_until
        if line != self.prev:
            if line == 0:
                self.fall = t
                if (self.in_frame and self.nbit % 10 == 9
                        and (self.header & 0x0F) != 0x0F):
                    self.pull_until = t + self.ACK_LOW
                    pulling = True
            elif self.fall is not None:
                low = t - self.fall
                if low >= self.START_MIN:
                    self.in_frame, self.nbit, self.header, self.eom = True, 0, 0, 0
                elif self.in_frame:
                    bit = 1 if low <= self.ONE_MAX else 0
                    pos = self.nbit % 10
                    if self.nbit < 8:
                        self.header = (self.header << 1) | bit
                    if pos == 8:
                        self.eom = bit
                    self.nbit += 1
                    if pos == 9 and self.eom:
                        self.in_frame = False
            self.prev = line
        return 1 if pulling else 0


def peers(bench):
    bench.gpio(CecFollower())
