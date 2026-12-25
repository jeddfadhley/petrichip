# ORDINAL-4: every wire toggles once per group; the order of the four toggles is the symbol

## Wires

Wire 0: Q0, idle 1. Wire 1: Q1, idle 1. Wire 2: Q2, idle 1. Wire 3: Q3, idle 1.
Captures are sampled at 50 MHz (1 sample = 20 ns); sample bit k is wire k (bits above bit 3, if any, are
ignored). Idle state = 1111.

## Message

A message is a JSON object `{"tag": T, "data": [D, ...]}`: T is an integer 0..255, data is a list of 0 to 15
integers 0..255 (may be empty), e.g. `{"tag": 5, "data": [200]}`. Payload bits = 8 + 8 x len(data) (8..128).
A receiver returns the list of messages in capture order, e.g. `[{"tag": 5, "data": [200]}, {"tag": 0, "data": []}]`.

## Signalling

An EDGE is a sample whose 4-bit value differs from the previous sample's; every edge must change exactly one
wire (a toggle; the level itself carries nothing). A GROUP is four consecutive edges of a message, edges
4g..4g+3 (counting from 0 at the message's first edge), and must toggle each of the four wires exactly once.
The order of the wires in the group is a permutation; its value V (0..23) is its position in dictionary
order of all 24 permutations (wire numbers written first-toggled first):
```
 0 0123   1 0132   2 0213   3 0231   4 0312   5 0321   6 1023   7 1032   8 1203   9 1230  10 1302  11 1320
12 2013  13 2031  14 2103  15 2130  16 2301  17 2310  18 3012  19 3021  20 3102  21 3120  22 3201  23 3210
```
Equivalently, with the order (a, x, y, z): V = 6a + 2b + c, where b = position (0..2) of x among the three
wires other than a sorted ascending, and c = position (0..1) of y among the two wires left, sorted ascending.
V 0..15 = one data nibble (value V). V 23 = SOF. V 18 = EOF. V 16, 17, 19, 20, 21, 22 are invalid.
Timing (nominal): 800 ns (40 samples) between consecutive edges inside a group; 2000 ns (100 samples) from
the last edge of one group to the first edge of the next group of the same message.

## Framing

A message is: SOF group; then the bytes B1..Bm as two nibble groups each, high nibble first; then EOF.
B1 = tag, B2..B(m-1) = data, Bm = check (so m = len(data) + 2, and the message has 2m + 2 = 6..36 groups,
always an even number, so every wire toggles an even number of times and the wires end idle).
Check: Bm = (7 + sum over i = 1..m-1 of i x Bi) mod 251 (0..250). Worked: tag 5, data [200]:
7 + 1x5 + 2x200 = 412; 412 mod 251 = 161 = 0xA1. Tag 0, data []: 7 + 0 = 7 = 0x07.
Messages are separated by silence (no edge) of at least 400 samples (8 us); a sender leaves 15 us to 50 us
(nominal 30 us). The capture starts and ends idle.
Receiver segmentation: list all edges by sample index. Consecutive edges less than 400 samples apart belong to
the same message; 400 or more apart starts a new message. For the cut-off rule only, the end of the capture
counts as an edge at index N (N = number of samples).

## Timing tolerance

RATE_TOL = 5 % (all durations together), plus 40 ns (2 samples) jitter on each edge.
Within a message, edge j (j >= 1, counting from 0) must follow edge j-1 by (sample index difference):
- 32..48 samples inclusive (640..960 ns) if j mod 4 is 1, 2 or 3 (inside a group);
- 80..120 samples inclusive (1600..2400 ns) if j mod 4 is 0 (start of the next group).
The silence between messages has only the 400-sample minimum; the lead-in before the first message is free.

## Errors

A receiver reports an error (and the capture is invalid) for each of:
- E1 the first sample of the capture is not the idle state 1111.
- E2 an edge that changes more than one wire.
- E3 an edge spacing inside a message outside its window above (timing outside tolerance), including any
  spacing of 49..79 or 121..399 samples.
- E4 cut off: fewer than 400 samples from the last edge of the capture to its end (N - index < 400).
- E5 the number of edges in a message is not a multiple of 4.
- E6 a group does not toggle each of the four wires exactly once.
- E7 the number of groups is odd or not in 6..36.
- E8 the first group is not SOF (23), or the last is not EOF (18), or any other group is not 0..15.
- E9 the check byte Bm differs from the computed check.
A message with any error is not returned; the other messages still are. The decode of a message stops at its
first error. An all-idle capture (no edges) is valid and holds no messages.

## Example

Message `{"tag": 5, "data": [200]}`: bytes 0x05, 0xC8, check 0xA1; groups SOF, 0, 5, 12, 8, 10, 1, EOF:
```
group :  SOF    0      5      12     8      10     1      EOF
V     :  23     0      5      12     8      10     1      18
order :  3210   0123   0321   2013   1203   1302   0132   3012
start :  0      4.4    8.8    13.2   17.6   22.0   26.4   30.8   (us, first edge of the group)
```
Inside a group the edges are at start, +0.8, +1.6, +2.4 us; the next group starts 2.0 us after its last edge
(group g's first edge at t = 4.4 x g us). Levels (Q3 Q2 Q1 Q0): 1111 -> t0 0111 -> t0.8 0011 -> t1.6
0001 -> t2.4 0000 (SOF done; all wires now low) -> t4.4 0001 -> t5.2 0011 -> t6.0 0111 -> t6.8 1111 -> ...
The 8th group (EOF, 3012) ends at t = 33.2 us with 1111. Then at least 400 samples of 1111.
