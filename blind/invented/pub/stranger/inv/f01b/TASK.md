# Task f01b: RECEIVE the protocol "TWO-OF-FOUR"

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

### TWO-OF-FOUR: one-wire line code of run groups with exactly two Long runs in four

Runs are Short or Long and are read in groups of four. Every group holds exactly
two Long runs, so every group lasts the same 10 units (self-clocking, framed).
Four of the six such patterns carry 2 bits; one starts a frame, one ends it.

## Wires

Wire 0: LINE, idle 1 (high). Sample bit 0 is LINE; other bits are ignored.

## Message

A JSON list of 1 to 8 integers, each 0..65535 (16-bit words), e.g. `[4660]` or
`[0, 65535]`. Payload bits = 16 x (number of words). A capture decodes to the
list of its messages in order, e.g. `[[4660], [0, 65535]]`.

## Signalling

Unit T = 400 ns = 20 samples. Short (S) run = 2 units, Long (L) run = 3 units.
Levels alternate at every edge. A group is four consecutive runs, always in
the order low, high, low, high (a group begins with a falling edge). Patterns
(runs in time order):
  LSSL = symbol 0   LSLS = symbol 1   SLSL = symbol 2   SLLS = symbol 3
  LLSS = START      SSL + gap = END (the 4th run is the high idle gap)
All other patterns are illegal. A symbol is 2 bits; each 16-bit word is 8
symbols, most significant pair first (bits 15-14, then 13-12, ... 1-0).

## Framing

Frame: START group; n data words (8 groups each); one CRC word (8 groups);
the END group: low S, high S, low L, then LINE stays high for the gap, at
least 10 units (200 samples) nominal; the sender may make it longer.
CRC-16: polynomial 0x1021, initial value 0xFFFF, no reflection, no final XOR,
over the data words split into bytes, high byte first: c = 0xFFFF; for each
byte: c ^= byte << 8; 8 times: c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000
else (c << 1) & 0xFFFF. Example: CRC-16([0x1234]) = CRC over bytes 12 34 =
0x0EC9; CRC-16 of ASCII "123456789" = 0x29B1.

## Timing tolerance

RATE_TOL = 3 % (all durations together), plus 40 ns (2 samples) jitter per
edge. A receiver measures each run as its number of samples n and classes it
(bounds inclusive): S: 33..47, L: 53..67; any other n is no class. A gap is a
high run with n >= 160. Receivers must use exactly these numbers (they decide
every case, including captures whose rate is off by more than RATE_TOL).

## Errors

Decode the runs of LINE in order (run 0 is the first sample's run). Any error
rejects the whole capture (report at least one problem string).
1. Run 0 is low, or the last run is low: error. Run 0 (high) is idle of any
   length. A capture with no samples or a single high run: valid, no messages.
2. Idle state (after run 0 or after an END gap): the next four runs form the
   first group of a frame. Read groups of four runs. If fewer than four runs
   remain in the capture: error, message cut off.
3. For each group: if any of runs 1-3 has no class: error. If runs 1-3 are
   S,S,L and this is not the frame's first group, it is END: run 4 must be a
   gap (n >= 160) else error; the frame ends and the gap is idle. Otherwise
   run 4 must have a class (else error) and the pattern must be START for the
   frame's first group (else error) and symbol 0-3 for every later group (else
   error: illegal group; START inside a frame is illegal too).
4. At END: the number of symbol groups must be a multiple of 8 and 16..72,
   else error. Words are formed from the symbols; the last word must equal
   CRC-16 of the others, else error. Otherwise the other words are a message.

## Example

Message `[4660]` (0x1234). CRC-16 = 0x0EC9.
Symbols: 0x1234 -> 0 1 0 2 0 3 1 0; 0x0EC9 -> 0 0 3 2 3 0 2 1.
Groups: START, LSSL LSLS LSSL SLSL LSSL SLLS LSLS LSSL,
LSSL LSSL SLLS SLSL SLLS LSSL SLSL LSLS, END.
Group k (START is k = 0) begins with a fall at 4k us (1 unit = 0.4 us); its
other edges follow its pattern. Edges (us), first groups and the end:
  START:  0.0 fall  1.2 rise  2.4 fall  3.2 rise
  LSSL:   4.0 fall  5.2 rise  6.0 fall  6.8 rise
  LSLS:   8.0 fall  9.2 rise 10.0 fall 11.2 rise
  ... (14 more data groups, each 4 us) ...
  LSLS:  64.0 fall 65.2 rise 66.0 fall 67.2 rise
  END:   68.0 fall 68.8 rise 69.6 fall 70.8 rise, then high (gap >= 3.2 us)
