# Task: EV1527 remote-control encoder transmitter on Chronium (Round 5)

**Protocol.** EV1527-type learning-code remote-control encoder (the 433 MHz
key-fob code; same pulse code as PT2262 / SC5262 / HX2262). Public spec: the
EV1527 OTP encoder datasheet (Silvan Chip/eV; sections "Code bits", "Code
word", data-code and preamble timing) and the PT2262 datasheet (Princeton
Technology; "Code word": bits followed by one sync bit). No URL is fixed
for these datasheets; the facts below are the ones the judge relies on.

**Your role.** The encoder: you drive the data output (DOUT) that would key
the RF transmitter. Nothing replies.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** DOUT on pin 8 = uo_out[0], push-pull, active high. No other pins.

**Settings fixed for this test.** EV1527 code: 20 code bits + 4 data bits
per word. Unit time T = 350 us (T = 4 oscillator clocks of the encoder;
350 us is the common value of 433 MHz fobs). Idle level low.

**One message.** A dict `{"code": c, "data": d}`, c = 0..0xFFFFF (20 bits,
bit i is code bit Ci), d = 0..15 (bit k is data bit Dk, key input Kk).
Example: `{"code": 0x3A5C1, "data": 0x9}`. Messages cover all-zero,
all-one, alternating and single-bit values as well as random ones.
**Payload bits of one message:** 24 (20 code + 4 data), so at most 7 host
words per message.

**What one message must put on the wire.** Exactly one code word (EV1527
"Code word"; PT2262 "Code word"):
1. the 24 bits in this order: C0, C1, ..., C19, then D0, D1, D2, D3;
2. then one sync (preamble) bit.

Each bit starts with a rising edge (EV1527 data-code timing):
- bit 0: high 1T (350 us), then low 3T (1050 us);
- bit 1: high 3T (1050 us), then low 1T (350 us);
- sync: high 1T (350 us), then low at least 31T (10.85 ms).

DOUT is low at all other times (EV1527: output low while no code word is
sent): low from setup() until the first word, between words (the sync low
may be followed by any extra idle low), and after the last word. Send no
other pulses. Messages are sent one code word each, in the order given.

**Timing limits the judge checks.** (EV1527 data-code and preamble timing,
with T = 350 us; the ratios 1:3, 3:1, 1:31 come from the datasheet's
4/12/124 oscillator-clock counts.)
- every 1T pulse 350 us +-10 %, every 3T pulse 1050 us +-10 %;
- the sync high 350 us +-10 %, the sync low at least 31T - 10 % (9.765 ms);
- line low before the first word and after the last one; no extra pulses;
- all 24 bits of each word match the message (code and data bits).

**The other side.** None (a receiver only listens).

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. After finish() the judge records 700,000 more clocks (40T);
the whole run may take at most 60,000,000 clocks.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
