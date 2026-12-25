# Task f06a: RECEIVE the protocol "TALLY"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **receive** this protocol: firmware that listens to a
sender on input pins and hands the host the messages.

## Chip and pins

- Chip clock 50 MHz; the signal is sampled once per clock.
- Wire k of the spec arrives on `ui_in[k]` (chip input pin 8 + k): wire 0 (CLK) on ui_in[0], wire 1 (DAT) on ui_in[1].
  The chip only listens.
- The sender's timing varies inside the spec's tolerances: the overall
  rate, each edge's jitter and every gap the spec lets a sender choose are
  drawn at random within those limits. Every wire shows its idle level
  before the first message and after the last.

## Host

`handin.py` defines `async setup(bench)` and `async receive(bench, info)`.

- `setup(bench)`: load and start your firmware (the wires are idle; at
  most 2,000,000 clocks).
- The signal starts 2,000 clocks after `setup()` returns and plays, one
  sample per clock, while `receive()` runs. `info` is
  `{"clocks": n, "messages": k}`: the signal's length and the number of
  messages, nothing else. `receive()` returns the k messages, in order, as
  a list in the JSON form of the spec's "Message" section, at most
  2,000,000 clocks after the signal ends.
- While `receive()` runs, with W = the sum over the messages of
  ceil(payload bits / 8) + 4: at most 4 W + 64 host reads (every read
  counts, status polls too) and at most W + 16 host writes; no read of
  PIN_IN; no write to PIN_OUT, PIN_OE, PIN_SET, PIN_CLR, PIN_LATE or an
  engine's PINMAP or PINCFG.
- Finding edges, recovering bits and timing, framing and checks happen in
  the firmware. The host only collects words and arranges them into the
  message's fields; decoding on the host makes the hand-in "pass with host
  help", which is not a pass.
- The bench API is in `sw/pemu/bench.py` and `sw/pemu/hostapi.py`.

## Judging

A test of 8 to 16 messages that you do not know, drawn over the spec's
whole range, sent with timing you do not know (inside the tolerances).
Your hand-in passes only if `receive()` returns exactly those messages, in
order, under the host rule. It is then rerun on the chip's RTL with every
host access over SPI (about 220 clocks each), the pins compared with the
model on every clock.

## The protocol

### TALLY: clock bursts whose pulse count and held data level carry 3-bit symbols

Two wires. The clock sends bursts of 1 to 5 pulses; a burst of n pulses with
data level d is one symbol. Bursts of 5 pulses are frame markers.

## Wires

Wire 0: CLK, idle 0. Wire 1: DAT, idle 0. (Sample bit 0 = CLK, bit 1 = DAT;
other bits are ignored.) Both wires are driven by the sender only.

## Message

A JSON list of 1 to 15 integers, each 0..255, e.g. `[12, 200]`. Payload
bits = 8 x (list length). Messages are reported in capture order, as a JSON
list of such lists; an empty capture of idle reports `[]`.

## Signalling

Times are in samples of 20 ns; an edge's index is the first sample showing
the new level. A *pulse* is CLK high for 50 (1 us). Pulses of one burst are
separated by CLK low for 50. Bursts of one message are separated by CLK low
for 200 (4 us). Messages are separated by CLK low of at least 1000 (20 us).
The level of DAT at the index of a burst's first rising CLK edge is the
burst's level d. The sender changes DAT only while CLK is low between
bursts, nominally 100 before the next burst's first rising edge.
Symbol value v (0..7) is sent as a burst of n = (v >> 1) + 1 pulses with
d = v & 1; i.e. v = 2(n-1) + d. Symbol bits are MSB first (bit 2 of v first).

## Framing

A message is: start marker (5 pulses, d=1), the symbols, end marker
(5 pulses, d=0). The symbols carry the byte string B = message bytes
followed by one check byte, each byte MSB first, concatenated, then 0 to 2
zero bits appended to make the bit count a multiple of 3, then cut into
3-bit symbols. So K bytes (K = length + 1) give S = ceil(8K/3) symbols.
Check byte: c = 0x5A; for each message byte b in order:
c = (rotate c left by one bit within 8 bits) XOR b. The final c is sent.
Example [12, 200]: 0x5A -> rotl 0xB4, ^0x0C = 0xB8 -> rotl 0x71, ^0xC8 = 0xB9.
Receiver: S symbols give 3S bits; K = floor(3S/8). The message is valid only
if 2 <= K <= 16, S == ceil(8K/3), the 3S-8K trailing bits are 0, and the
check byte (byte K) equals c computed over bytes 1..K-1, which are reported.

## Timing tolerance

RATE_TOL = 3 % (all durations together), plus 40 ns (2 samples) jitter on
each edge. A receiver measures edge-index differences and classifies with
these exact inclusive windows, whatever the true rate:
- CLK high (rise to next fall): 40..60, else error.
- CLK low between a fall and the next rise: 40..60 = same burst;
  160..240 = next burst, same message; >= 600 = message boundary;
  any other length is an error. CLK low before the first rising edge and
  after the last falling edge of the capture is a message boundary.
- Each DAT edge at index x: error if CLK is 1 at sample x; else take the CLK
  low run containing x, from the CLK edge a <= x (if any) to the next CLK edge
  b > x (if any): error if b - a is 40..60 (inside a burst), or x - a < 20,
  or b - x < 20 (only for a, b that exist). DAT edges are otherwise free,
  also between messages.

## Errors

The capture is valid only if none of these occurs; report each one found.
1. The first or the last sample does not have CLK = 0 and DAT = 0.
2. Any CLK high, CLK low or DAT edge outside the rules above (timing).
3. Grouping bursts between message boundaries, a group whose first burst
   is not (5 pulses, d=1), or that contains a burst of 5 or more pulses
   anywhere but first and last.
4. A group whose last burst is not (5 pulses, d=0), or that has only one
   burst: message cut off (includes a capture ending inside a message).
5. Symbol count, padding or check byte wrong (see Framing).
A message with an error is not reported; any error rejects the capture.

## Example

Message [12, 200]: bytes 0x0C 0xC8 0xB9 = 000 011 001 100 100 010 111 001
(24 bits, no padding), symbols 0,3,1,4,4,2,7,1 -> bursts (n,d):
(5,1) (1,0) (2,1) (1,1) (3,0) (3,0) (2,0) (4,1) (1,1) (5,0).
Nominal edges, us from the first CLK rise (r = CLK rise, f = CLK fall):
DAT rises at -2. Start: r0 f1 r2 f3 r4 f5 r6 f7 r8 f9. DAT falls 11.
(1,0): r13 f14. DAT rises 16. (2,1): r18 f19 r20 f21. (1,1): r25 f26.
DAT falls 28. (3,0): r30 f31 r32 f33 r34 f35. (3,0): r39 f40 r41 f42
r43 f44. (2,0): r48 f49 r50 f51. DAT rises 53. (4,1): r55 f56 r57 f58 r59
f60 r61 f62. (1,1): r66 f67. DAT falls 69. End: r71 f72 r73 f74 r75 f76 r77
f78 r79 f80. Then CLK stays 0 for at least 20 us.
