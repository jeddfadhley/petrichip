# Task f13a: RECEIVE the protocol "QUINTRUN"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **receive** this protocol: firmware that listens to a
sender on input pins and hands the host the messages.

## Chip and pins

- Chip clock 50 MHz; the signal is sampled once per clock.
- Wire k of the spec arrives on `ui_in[k]` (chip input pin 8 + k): wire 0 (LINE) on ui_in[0].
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

### QUINTRUN: one wire, every run is a base-5 digit, bytes in GF(5) error-correcting blocks

Durations in samples of 20 ns (50 MHz); a run is a maximal stretch at one level.

## Wires

Wire 0: LINE, idle 1 (high).

## Message

A JSON list of 1 to 16 integers, each 0..255, e.g. `[167, 3]`.
Payload bits = 8 x (list length).

## Signalling

Inside a frame every run, high or low, is one symbol s in 0..4. Nominal
length of symbol s: 40 + 30*s samples (40, 70, 100, 130, 160 = 0.8 .. 3.2 us).
A receiver classifies a run of length n as:
symbol 0 if 26<=n<=54, 1 if 56<=n<=84, 2 if 86<=n<=114, 3 if 116<=n<=144,
4 if 146<=n<=174. Any other length (25 or less, 55, 85, 115, 145, 175 or more)
is not a symbol. Runs strictly alternate in level, so the level carries no data.

Block code (one byte value v, 0..624 allowed by the code, 0..255 used):
digits d1 d2 d3 d4 = base-5 digits of v, most significant first
(v = 125*d1 + 25*d2 + 5*d3 + d4). Checks, all mod 5:
c1 = -(d1 + d2 + d3 + d4) mod 5;  c2 = -(1*d1 + 2*d2 + 3*d3 + 4*d4) mod 5.
A block is the 6 symbols d1 d2 d3 d4 c1 c2, sent in that order.

Decoding a received block r1..r6 (always done, never skipped):
A = (r1+r2+r3+r4+r5) mod 5;  B = (r1+2*r2+3*r3+4*r4+r6) mod 5.
- A=0, B=0: no change.   - A=0, B!=0: r6 := (r6 - B) mod 5.
- A!=0: w = B * inv(A) mod 5, with inv(1)=1, inv(2)=3, inv(3)=2, inv(4)=4;
  if w=0 then r5 := (r5 - A) mod 5, else r_w := (r_w - A) mod 5 (w = 1..4).
Then v = 125*r1 + 25*r2 + 5*r3 + r4 (0..624). This corrects any one wrong
symbol per block; the receiver accepts the corrected value silently.

## Framing

A frame is: START (a low run, nominal 250), then 6*(N+1) symbol runs, the
first one high: the header block (value N = number of bytes, 1..16), then one
block per byte in message order. The last symbol run is low; the line then
goes high and stays high for the inter-frame gap, nominal >= 500 (sender
minimum 400) before the next START, and for >= 1000 after the last frame.
A receiver classifies a low run as START if 220 <= n <= 280.

Receiver procedure on the capture's runs R1..RM:
1. R1 must be high (any length). RM must be high. Set i = 2.
2. While i <= M: Ri must be a START (else error). Then the next 6 runs are
   the header block, decoded as above giving N; N must be 1..16. Then 6*N
   more runs, block by block, each decoded value must be <= 255. Every one of
   these runs must classify as a symbol, and none of them may be RM (the last
   run of the capture is never a symbol: frame cut off). The run after the
   last symbol (high) must have length >= 300 (counted to the end of the
   capture if it is RM); it ends the frame, the message is complete, and i
   moves to the run after it.
Messages = all frames, in order. An idle capture (one run): none, no errors.

## Timing tolerance

RATE_TOL = 3 %: a sender's durations may all be scaled by one factor within
0.97..1.03, and each edge may move a further +-40 ns (2 samples). With that,
every symbol and START stays at least 4 samples inside its window above and
every gap stays >= 300. A receiver applies exactly these windows (no rate estimate).

## Errors

The capture is invalid (receiver reports a problem) if any of these occurs:
- R1 or RM low (not idle at start; line low at the end = cut off);
- a low run outside a frame that is not a START (220..280);
- a run inside a frame (header or data block) that is not a symbol;
- a frame that needs RM or runs past it as a symbol (cut off);
- header value N (after correction) outside 1..16;
- a data block value (after correction) above 255;
- the high run after a frame's last symbol shorter than 300.
Nothing else is an error; corrected symbols are not errors.

## Example

Message `[167]`. Header N=1: digits 0 0 0 1, c1 = -1 mod 5 = 4,
c2 = -(4*1) mod 5 = 1 -> block 0 0 0 1 4 1.
Byte 167 = 1*125 + 1*25 + 3*5 + 2: digits 1 1 3 2, c1 = -7 mod 5 = 3,
c2 = -(1+2+9+8) = -20 mod 5 = 0 -> block 1 1 3 2 3 0.
Nominal signal, times in samples from the START falling edge (t=0):
fall 0 (START), rise 250, fall 290, rise 330, fall 370, rise 440, fall 600,
rise 670 | fall 740, rise 810, fall 940, rise 1040, fall 1170, rise 1210,
then high (gap / idle). Run lengths: L250 | H40 L40 H40 L70 H160 L70 |
H70 L70 H130 L100 H130 L40.
Correction example: if the third data symbol arrives as 0 (run of 40
instead of 130): block 1 1 0 2 3 0, A = 7 mod 5 = 2, B = 11 mod 5 = 1,
w = 1*inv(2) = 3, r3 := (0 - 2) mod 5 = 3, v = 167.
