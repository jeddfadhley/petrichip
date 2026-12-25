# QUARUN: one-wire quaternary run-length code with a run-stuffed double-long flag

## Wires

Wire 0: DATA, idle 0 (low). Driven by the sender only.

## Message

One message is a JSON list of 1 to 16 integers, each 0..255 (bytes), e.g. `[242]` or
`[1, 2, 3]`. Payload bits = 8 x (number of bytes). A receiver returns the messages of a
capture in order, e.g. `[[242], [1, 2, 3]]`; an all-idle capture gives `[]`.

## Signalling

Sample i is one 20 ns sample. A *run* is a maximal stretch of consecutive samples at the
same level; its length n is counted in samples. Unit U = 1 us = 50 samples. Each run inside
a frame belongs to a class by its length (inclusive ranges; nothing else is a class):

| class | nominal | accepted n (samples) |
|-------|---------|----------------------|
| 1U    | 50      | 43..57               |
| 2U    | 100     | 91..109              |
| 3U    | 150     | 139..161             |
| 4U    | 200     | 187..213             |

A data symbol is 2 bits, value v = 0..3, sent as one run of class (v+1)U. Runs alternate
level, so the level carries no data. A byte is 4 symbols, most significant pair first:
bits 7-6, 5-4, 3-2, 1-0. Example: 0xF2 = 11 11 00 10 -> symbols 3,3,0,2.

## Framing

A frame is this run sequence; its first run is high (it starts with the rising edge
out of idle):
1. Opening flag: one 4U run (high), one 4U run (low).
2. Body: the symbols of the payload bytes, then of the check byte. **Stuffing:** right
   after every 4U data run (symbol 3) the sender adds one 1U stuff run. So the body never
   contains two 4U runs in a row.
3. Closing flag: two 4U runs.
4. Tail: if the second closing run is low, the sender adds one 1U high run (so the line
   can return low). Then the line goes low (idle).
Between frames, and before the first and after the last, the line is low for at least
20 us (sender). A receiver counts a low run of 600 samples (12 us) or more as idle.

Check byte: CRC-8, polynomial 0x2F (x^8+x^5+x^3+x^2+x+1), initial value 0x00, bytes
MSB first, no reflection, no final XOR, over the payload bytes only. For each byte b:
c = c XOR b; then 8 times: if c bit 7 is 1, c = ((c << 1) XOR 0x2F) AND 0xFF, else
c = (c << 1) AND 0xFF. Worked example, payload [0xF2]: c = 0xF2, then after each shift
0xCB, 0xB9, 0x5D, 0xBA, 0x5B, 0xB6, 0x43, 0x86 -> check 0x86. Payload [1,2,3] -> 0x82.

Receiver (normative). Split the capture into runs. The first run of the capture must be
low (any length). The last run of the capture, if low, is idle whatever its length.
Outside a frame, low runs are idle and the next high run starts a frame. In a frame:
- The first two runs must both be class 4U.
- Then repeat: take the next run R. If R is class 1U, 2U or 3U it is symbol 0, 1 or 2.
  If R is class 4U, take the run after it, R2: if R2 is 1U, R is symbol 3 and R2 is
  dropped; if R2 is 4U, R and R2 are the closing flag and the body ends; anything
  else is an error.
- After the closing flag: if its second run was low, the next run (high) must be class
  1U. The low run after that (or right after the closing flag if its second run was high)
  must be at least 600 samples long, unless it is the last run of the capture.
- The body's symbol count must be a multiple of 4; it forms 2..17 bytes (4 symbols per
  byte as above); the last byte must equal the CRC-8 of the bytes before it. Those
  bytes are the message.

## Timing tolerance

RATE_TOL = 3 %: all durations together may be off by up to 3 %; each edge may further
move by up to +-40 ns (2 samples). Such a sender always produces runs inside the windows
above. A receiver accepts exactly the class windows above (no rate tracking, no
averaging) and idle runs of >= 600 samples; it rejects everything else as listed below.

## Errors

A receiver reports an error (and the capture is invalid) when:
- the capture starts high, or ends high (a message cut off);
- a frame run that must be classified lies in no class window (timing);
- the opening flag is not two 4U runs; a 4U data run is followed by a run that is neither
  1U nor 4U (missing stuff); the tail is not 1U; the idle after a frame is < 600 samples;
- a run a frame still needs is the last run of the capture (message cut off);
- the symbol count is not a multiple of 4, or the frame has fewer than 2 or more than
  17 bytes; or the check byte is wrong.
After an error, skip to the next low run of >= 600 samples; the capture stays invalid.

## Example

Message `[242]` (0xF2), check 0x86. Symbols 3,3,0,2 | 2,0,1,2. Runs in units:
`4 4 | 4 (1) 4 (1) 1 3 3 1 2 3 | 4 4 | 1` (stuff runs in brackets, then the closing flag,
whose second run is low, so a 1U tail follows). Nominal edges, idle before, t in us:
30.0 rise, 34 fall, 38 rise, 42 fall, 43 rise, 47 fall, 48 rise, 49 fall, 52 rise,
55 fall, 56 rise, 58 fall, 61 rise, 65 fall, 69 rise (tail), 70 fall; then idle (low).
