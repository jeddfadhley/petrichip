# TURNSTILE: one wire; each data edge carries its direction plus the length of the interval before it

## Wires

Wire 0: LINE, idle 0. Only bit 0 of a sample is LINE; any other bits are ignored.

## Message

JSON form: a list of 1 to 15 integers, each 0..255, e.g. `[165]` or `[1, 2, 3]`.
Payload bits = 8 x (number of integers). A capture decodes to the list of its
messages in order, e.g. `[[165], [1, 2, 3]]`; a capture with no edges gives `[]`.

## Signalling

Times are in samples of 20 ns (50 MHz). U = 50 samples (1 us). An edge's time
is the index of the first sample showing the new level; an interval is the
difference of two consecutive edge times. Edges alternate rise/fall.
Every interval inside a message is one of: T = 1U (50), A = 2U (100), B = 3U (150).
- The first edge of a message is the START edge (a rise; it carries nothing).
- Every later edge whose preceding interval is A or B is a DATA edge and carries
  one 2-bit symbol: high bit = its direction (rise = 1, fall = 0); low bit =
  its preceding interval (A = 0, B = 1).
- Every edge whose preceding interval is T is a TURN edge and carries nothing.
  A sender puts a TURN edge (T after the previous edge) only when the next data
  edge must have the same direction as the previous START/DATA edge; otherwise
  the next data edge follows the previous edge directly. Two T intervals in a
  row are never sent.
- After the last data edge, if LINE is high, the sender adds a CLOSING edge (a
  fall) one T later. If LINE is low no closing edge is sent.
Symbols are grouped four to a byte, first symbol = bits 7..6, last = bits 1..0.

## Framing

On the wire a message is: START, the data symbols of its N bytes (N = 1..15)
then of one check byte K (4 x (N + 1) data edges), then the CLOSING edge if
needed. Then the line stays low for at least 800 samples (nominal) before the
next START edge. A receiver splits the edges into messages at every interval
of 400 samples or more (a "gap"); each group of edges between gaps is one message.
Check byte K: c = 0x5A; for each data byte b in order: c = rotate-left-1(c)
(8 bit: c = ((c << 1) | (c >> 7)) & 0xFF), then c = c XOR b. K = final c.
Example [1, 2, 3]: 0x5A -> 0xB4^0x01 = 0xB5 -> 0x6B^0x02 = 0x69 -> 0xD2^0x03 = 0xD1. K = 0xD1.

## Timing tolerance

RATE_TOL = 3 %: all durations together may be 0.97 .. 1.03 x nominal; each
edge may additionally be off by up to 2 samples (40 ns). A receiver classifies
each interval inside a message with these windows (inclusive, in samples):
T = 42..58, A = 90..110, B = 138..162. Any other value under 400 is an error.
Senders must leave gaps of at least 800 samples nominal (>= 776 after tolerance).

## Errors

The capture is invalid (receiver reports a problem) if any of these holds:
1. The first sample of the capture has LINE = 1.
2. Fewer than 400 samples from the last edge's time to the end of the capture
   (count = capture length - last edge time): message cut off.
3. A message (group between gaps) has an odd number of edges (it does not end low).
4. An interval inside a message is in none of the windows T, A, B.
5. Two consecutive intervals in a message are both T.
6. The number of data edges in a message is not a multiple of 4 or is not
   between 8 and 64 (i.e. not 2..16 bytes including K).
7. The check byte K does not match the data bytes.
Messages with no error are returned in order; the capture is valid only if no
message has an error. A capture that is all low is valid and has no messages.

## Example

Message `[165]` (0xA5). K = rotl(0x5A) ^ 0xA5 = 0xB4 ^ 0xA5 = 0x11.
Bytes A5 11 -> symbols 10 10 01 01 | 00 01 00 01.
Nominal edges (time in samples from the START edge: direction, interval, role):
    0 rise START          50 fall T turn        150 rise A data 10
  200 fall T turn        300 rise A data 10     450 fall B data 01
  500 rise T turn        650 fall B data 01     700 rise T turn
  800 fall A data 00     850 rise T turn       1000 fall B data 01
 1050 rise T turn       1150 fall A data 00    1200 rise T turn
 1350 fall B data 01    (line low: no closing edge), then >= 800 samples low.
A message whose last symbol is a rise ends with a closing fall 50 samples later.
