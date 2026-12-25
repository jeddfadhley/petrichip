# Task f13b: RECEIVE the protocol "WEAVE-8"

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

### WEAVE-8: clock + data, sampled on both clock edges, bit-interleaved [8,4,4] nibble codewords

Durations in samples of 20 ns (50 MHz). An edge's index is the index of the
first sample at the new level. All comparisons are on integer indices.

## Wires

Wire 0: CLK, idle 0. Wire 1: DAT, idle 0.

## Message

A JSON list of 1 to 16 integers, each 0..255, e.g. `[92]`.
Payload bits = 8 x (list length).

## Signalling

Each CLK edge, rising or falling, carries one bit: the DAT level at the
CLK edge's index. Nominal: one CLK edge every 50 samples (1 us); the sender
changes DAT only midway (25 samples) between CLK edges, and returns DAT to 0
25 samples after a frame's last CLK edge. Bits are sent in the order below.

Codeword of a nibble n = n3 n2 n1 n0 (n3 = most significant): 8 bits sent
in the order n3 n2 n1 n0 p3 p2 p1 p0, where (^ = XOR)
p3 = n3^n2^n1,  p2 = n3^n2^n0,  p1 = n3^n1^n0,  p0 = n2^n1^n0.
Decoding a received codeword: recompute p3..p0 from the received n3..n0,
XOR with the received p3..p0 to get the syndrome S = s3 s2 s1 s0 (4 bits).
S = 0000 or a single 1 (1000, 0100, 0010, 0001): n is the received nibble.
S = 1110: flip n3; 1101: flip n2; 1011: flip n1; 0111: flip n0.
Any other S (two or four 1s): the codeword is uncorrectable (error).

## Framing

A frame of N bytes (N = 1..16) is 8 + 16*N bits = that many CLK edges, so
CLK starts and ends at 0:
1. Header: the codeword of nibble N-1 (8 bits).
2. Data: byte i (i = 0..N-1) gives codewords W(2i) = codeword of its high
   nibble and W(2i+1) = codeword of its low nibble; W has 2N codewords.
   They are sent interleaved: for bit position j = 1..8 (j = 1 is n3,
   j = 8 is p0), for m = 0..2N-1: bit j of W(m). Data bit q (q = 0 first)
   is therefore bit j = 1 + q div 2N of W(q mod 2N).
Between frames CLK stays still for the gap: nominal 500 (sender minimum 300).

Receiver procedure. Let c1 < c2 < ... be the indices of all CLK edges.
- Frames: c1 starts a frame. For each k > 1, d = c(k) - c(k-1): if
  38 <= d <= 62 c(k) belongs to the same frame; if d >= 150 c(k) starts a
  new frame; any other d (37 or less, 63..149) is an error.
- For each frame of E edges: bit k = DAT level at the k-th edge's index.
  E must be >= 8. Decode the header; N = header nibble + 1; E must equal
  8 + 16*N. Decode every data codeword (de-interleave as above); none may be
  uncorrectable. Byte i = 16 * (nibble of W(2i)) + (nibble of W(2i+1)).
- Messages = all frames, in order. A capture with no CLK edge: none.
DAT may change at any time no closer than 11 samples to any CLK edge
(also between frames); apart from that DAT is not checked.

## Timing tolerance

RATE_TOL = 3 %: all of a sender's durations may be scaled by one factor in
0.97..1.03, and each edge may move a further +-40 ns (2 samples). Then CLK
spacing stays in 43..57, DAT edges stay >= 19 samples from CLK edges and
gaps stay >= 280. Receivers apply exactly the limits above (38..62 within a
frame, >= 150 between frames, DAT edge never within 10 of a CLK edge) without estimating the rate (setup/hold margin 200 ns).

## Errors

The capture is invalid (receiver reports a problem) if any of these occurs:
- the first sample has CLK or DAT at 1 (not idle at the start);
- the last sample has CLK or DAT at 1, or the capture has fewer than 150
  samples from the last CLK edge's index to its end (L - c_last < 150 with
  L samples): cut off;
- a DAT edge u and a CLK edge t with |u - t| <= 10 (setup/hold violation);
- a CLK edge spacing d <= 37 or 63 <= d <= 149;
- a frame with fewer than 8 edges, or E != 8 + 16*N (cut off / too long);
- an uncorrectable header or data codeword.
Nothing else is an error; corrected bits are not errors.

## Example

Message `[92]` (0x5C), N = 1. Header nibble 0 -> codeword 00000000.
High nibble 5 = 0101: p3 = 0^1^0 = 1, p2 = 0^1^1 = 0, p1 = 0^0^1 = 1,
p0 = 1^0^1 = 0 -> W(0) = 01011010. Low nibble 12 = 1100 -> W(1) = 11000011.
Interleaved data: 01 11 00 10 10 00 11 01. Frame bits (24):
00000000 0111001010001101.
Nominal edges, samples from the first CLK edge (t = 0): CLK toggles at
0, 50, 100, ..., 1150 (24 edges: rises at 0, 100, ..., falls at 50, 150, ...).
DAT rises 425, falls 575, rises 675, falls 725, rises 775, falls 825,
rises 975, falls 1075, rises 1125, falls 1175; then both idle.
Correction: W(0) received as 01111010 (n1 flipped): received n = 0111
gives p3..p0 = 0^1^1, 0^1^1, 0^1^1, 1^1^1 = 0001; S = 0001 ^ 1010 = 1011
-> flip n1 -> n = 0101 = 5. Any two flipped bits give an S with two or four
1s: uncorrectable, the capture is rejected.
