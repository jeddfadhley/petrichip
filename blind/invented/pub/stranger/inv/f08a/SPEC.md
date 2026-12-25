# OTQ-4 (Odd-Toggle Quad): octal digits sent as odd-sized sets of wires that toggle together

Times are in samples of 20 ns (50 MHz). Sample bit k = wire k. "Edge on wire k
at index i": sample i differs from sample i-1 on wire k (i >= 1).

## Wires

Wire 0: A0, idle 0. Wire 1: A1, idle 0. Wire 2: A2, idle 0. Wire 3: P, idle 0.
All four are driven by the sender only; there is no separate clock wire.
Sample bits above bit 3 are not part of the signal and are ignored.

## Message

A message is a JSON list of 1 to 10 integers ("words"), each 0..4095,
e.g. `[1234, 7]`. Payload bits = 12 x (number of words). A capture decodes
to the JSON list of its messages in order, e.g. `[[1234, 7], [0]]`.

## Signalling

A symbol is an EVENT: a set of wires that each toggle once, at the same
nominal instant. A symbol carries a digit v (0..7, bits v2 v1 v0):
A0 toggles if v0 = 1, A1 if v1 = 1, A2 if v2 = 1, and P toggles if
v0+v1+v2 is EVEN. So every event toggles an odd number of wires (1 or 3).
Receiver: the event's MASK has bit k set if wire k toggled; v = MASK & 7.
Events of one message follow each other every 50 samples (1 us) nominal.
Each word is 4 digits, most significant first: word = 512*d0 + 64*d1 + 8*d2 + d3.

## Framing

All wires are 0 before a message. A message of W words is exactly 4W+4 events:
4W data digits, then 3 check digits, then 1 CLOSING event whose mask is the
XOR of all earlier masks of the message, so that all wires are 0 again.
Messages are separated by gaps (sender: 300 to 800 samples nominal from the
closing event to the next message's first event). The first event of the
capture starts a message; no minimum idle time precedes it.

Check: c = 0; for each data digit v in order: c = (c*11 + v + 1) mod 509.
The check digits are c div 64, (c div 8) mod 8, c mod 8 (each 0..7).

Receiver algorithm (decides every case):
1. Find all edges. Grouping: take the earliest edge not yet grouped, at index
   t; the event is every edge (any wire) with index t..t+12 inclusive; t is the
   event's time. Repeat. A wire with two edges inside one event is an error.
2. For consecutive events, d = t(next) - t(this). If 42 <= d <= 58 the next
   event belongs to the same message. If d >= 250 the next event starts a new
   message. Any other d is a timing error (the next event then starts a new
   message, for bookkeeping only).
3. Each event's mask must have an odd number of bits (1 or 3) - else error.
4. A message must have 8, 12, ..., 44 events (4W+4, W = 1..10) - else error.
5. After a message's last event (levels at that event's last edge) all four
   wires must be 0 - else error. The first sample of the capture must be 0.
6. Digits = mask & 7 of each event except the closing one. Recompute c from
   the 4W data digits; it must equal 64*k0 + 8*k1 + k2 of the check digits.
7. If fewer than 250 samples follow the last event of the capture
   (capture length - t < 250), the message is cut off: error.
Every edge belongs to some event; no edge is ever ignored.

## Timing tolerance

RATE_TOL = 5 %: all durations together may be scaled by 0.95 .. 1.05.
Each edge may be off by a further +-2 samples (40 ns) jitter, independently,
including skew between the wires of one event. The windows above (event
spread 0..12, interval 42..58, gap >= 250) are exact and inclusive and
already contain these tolerances plus rounding: a receiver accepts exactly
these and nothing else. The sender keeps the wires of one event within
4 samples of each other, and never toggles a wire twice within 25 samples.

## Errors

A capture is valid only if none of these occur; otherwise the receiver
reports at least one problem (the messages it returns then do not matter):
- the first sample is not all 0; a wire with two edges in one event;
- an interval between events outside 42..58 and below 250 (timing);
- an event toggling 2 or 4 wires; a message whose event count is not 8..44 step 4;
- wires not all 0 after a message's last event;
- the check does not match;
- the capture ends fewer than 250 samples after the last event (cut off).
An all-idle capture is valid and decodes to `[]`.

## Example

Message `[1234, 7]`: 1234 = digits 2,3,2,2; 7 = digits 0,0,0,7.
Check: c = 3, 37, 410, 441, 271, 437, 227, 469 after each digit
(e.g. (0*11+2+1) mod 509 = 3, (3*11+3+1) mod 509 = 37). 469 = 7*64 + 2*8 + 5,
so check digits 7, 2, 5. Masks (P A2 A1 A0): 0010 1011 0010 0010 1000 1000 1000
0111 | 0111 0010 1101 | closing 1110 (XOR of the 11 before).
Nominal signal, message starting at sample 1200, wire levels written P A2 A1 A0:
1200 0000->0010, 1250 ->1001, 1300 ->1011, 1350 ->1001, 1400 ->0001,
1450 ->1001, 1500 ->0001, 1550 ->0110, 1600 ->0001, 1650 ->0011,
1700 ->1110, 1750 ->0000 (closing). Then all wires stay 0 for >= 250 samples.
