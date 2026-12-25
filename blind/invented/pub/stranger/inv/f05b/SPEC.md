# RAILFLIP-T2: two-rail toggle bits, alternating-polynomial CRC-8, parity close

All times are in samples of 20 ns (50 MHz), counted from the capture's first
sample (index 0). An *edge* of a wire is a sample index i >= 1 whose level
on that wire differs from sample i-1; its time is i.

## Wires

Wire 0: Z, idle 0. Wire 1: O, idle 0. (Bit 0 of a sample is Z, bit 1 is O.)

## Message

JSON object `{"ch": c, "words": [w, ...]}`: c is 0..7; words is a list of
0 to 7 integers, each 0..65535. Example `{"ch": 5, "words": []}`.
Payload bits = 6 + 16 x len(words) (max 118).

## Signalling

Every bit is exactly one edge (a toggle, either direction): an edge on Z
is a 0, an edge on O is a 1. Bits follow each other every T = 50 samples
(1 us), so the edges of a frame, taken in time order over both wires, are
50 samples apart. Both wires changing in the same sample is an error.
Every field is sent most significant bit first.

## Framing

Frame bits, in order: ch (3 bits), k = len(words) (3 bits), each word
(16 bits), CRC (8 bits), closing (2 bits): 16k+16 bits in all.

CRC: an 8-bit register R starts at 0xFF. For each bit b of ch, k and the
words (the first 6+16k frame bits), numbered j = 0, 1, 2, ... in sent order:
  P = 0x07 if j is even, 0x31 if j is odd;
  f = (bit 7 of R) XOR b;  R = (R << 1) AND 0xFF;  if f = 1: R = R XOR P.
The CRC sent is the final R. Worked example, ch 5, k 0: bits 1,0,1,0,0,0:
j0 b1 f0 R=0xFE; j1 b0 f1 R=0xCD; j2 b1 f0 R=0x9A; j3 b0 f1 R=0x05;
j4 b0 f0 R=0x0A; j5 b0 f0 R=0x14. CRC = 0x14 = 0,0,0,1,0,1,0,0.
(Second check: ch 5, words [1] gives CRC 0xEB.)

Closing: count the zeros among the first 14+16k bits (everything before
the closing). If that count is even the closing is 1,1; if odd it is 0,1.
This leaves both wires low after the frame.

Frames are separated by at least 20T (1000 samples nominal) with no edge.
Receiver procedure (decides every capture):
1. Sample 0 must have both wires low. The first edge must be at t >= 500.
2. Take all edges of both wires in time order. For consecutive edges at
   t1 < t2: if 40 <= t2-t1 <= 60 they are in the same frame; if
   t2-t1 >= 500 a new frame starts at t2; anything else is an error.
3. Just before a frame's first edge and just after its last edge both
   wires must be low. The capture must go on for at least 500 samples
   after the last edge of the last frame (t_end - t_last >= 500, where
   t_end is the number of samples).
4. A frame of n bits: n >= 6; k = bits 3..5; n must equal 16k+16; the CRC
   field must equal R computed as above; the closing must follow the rule.
   Then ch = bits 0..2 and the words are the message. Report in order.
5. A capture with no edge (both wires low throughout) holds no messages.

## Timing tolerance

RATE_TOL = 3 %: all durations of a sender together may be scaled by any
factor in 0.97..1.03; in addition each edge may be off by up to +-2
samples (40 ns). A receiver accepts exactly the windows above: bit
intervals 40..60 samples (inclusive), frame gaps >= 500. Senders keep frame
gaps >= 1000 samples nominal. No other tolerance; no rate tracking.

## Errors

A receiver reports an error, and the capture is invalid, when:
- sample 0 is not both-low, or the first edge is before t = 500;
- both wires change in the same sample;
- an interval between consecutive edges is < 40, 61..499;
- a wire is high just before a frame's first edge or after its last edge;
- a frame has < 6 bits, or n != 16k+16;
- the CRC field differs from the computed R; the closing is wrong;
- the capture is cut off: fewer than 500 samples after the last edge.
After an error a receiver may stop; the capture is invalid either way.

## Example

`{"ch": 5, "words": []}`: bits 101 000, CRC 00010100, zeros so far = 10
(even) -> closing 11. Frame bits: 1 0 1 0 0 0 0 0 0 1 0 1 0 0 1 1.
Edges (nominal, t relative to the first edge): t=0 O rises, 50 Z rises,
100 O falls, 150 Z falls, 200 Z rises, 250 Z falls, 300 Z rises, 350 Z
falls, 400 Z rises, 450 O rises, 500 Z falls, 550 O falls, 600 Z rises,
650 Z falls, 700 O rises, 750 O falls. Both wires are low after it; at
least 1000 samples of idle follow. Decoded: `[{"ch": 5, "words": []}]`.
