# Task f17a: RECEIVE the protocol "SEESAW"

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

### SEESAW: one wire, 2 bits per cell carried by the ratio HIGH/LOW of the cell

Each data cell is a LOW run then a HIGH run; its value is the class of
HIGH/LOW. No calibration: each cell is its own reference, so the time unit
may differ from cell to cell anywhere from 1 us to 4 us.

## Wires

Wire 0: LINE, idle 0. (One wire. Other bits of a sample are ignored.)

## Message

JSON: a list of 1 to 16 integers, each 0..255 (data bytes), e.g. `[18, 200]`.
Payload bits = 8 x number of bytes. A list is the message; nothing else.

## Signalling

Times are in units u. The sender picks u per cell, anywhere in 1-4 us
(50-200 samples); nominal u = 2 us. A cell is LOW for a units,
then HIGH for b units, both with the same u:

| value | LOW a | HIGH b | HIGH/LOW |
|-------|-------|--------|----------|
| 0 | 3 | 1 | 1/3 |
| 1 | 4 | 3 | 3/4 |
| 2 | 3 | 4 | 4/3 |
| 3 | 1 | 3 | 3 |

Each byte is 4 cells, most significant bit pair first (value of cell 1 =
bits 7-6, ..., cell 4 = bits 1-0).

## Framing

Message on the wire: rising edge, HEADER (HIGH, 2 u), then the cells of
every data byte in order, then the 4 cells of the CHECK byte, then LINE
falls (end of the last cell's HIGH) and stays low for the GAP: at least
25 us (nominal 50 us) before the next message's rising edge; after the
last message LINE stays low to the end of the capture.

CHECK: c = 0xA5; for each data byte d in order: c = rotl8(c) XOR d, where
rotl8(c) = ((c << 1) | (c >> 7)) AND 0xFF. CHECK = final c.
Example `[18, 200]`: rotl8(0xA5)=0x4B, ^0x12 = 0x59; rotl8(0x59)=0xB2,
^0xC8 = 0x7A. CHECK = 0x7A (cells 1,3,2,2). `[27]` gives CHECK 0x50.

Receiver procedure (exact; all lengths in samples; an edge is at sample i
when sample i differs from sample i-1; a run is the samples between edges):
1. If sample 0 has LINE = 1: error, stop. (An empty capture is valid, no messages.)
2. The first rising edge, and every rising edge after a GAP, starts a
   message. Its first HIGH run is the HEADER: needs 40 <= length <= 999.
3. Then read runs: a LOW run of length >= 1000 is the GAP and ends the
   message (it may reach the end of the capture). Otherwise the LOW run
   (length L, needs L >= 40) and the HIGH run after it (length H, needs
   40 <= H <= 999) form one cell. If the HEADER, a cell HIGH run, or a LOW
   run shorter than 1000 reaches the last sample of the capture: error
   "cut off", stop.
4. Cell value, in integer arithmetic (else error "ratio in no class"):
   value 0 if 15H >= 4L and 12H <= 5L; value 1 if 5H >= 3L and 16H <= 15L;
   value 2 if 15H >= 16L and 3H <= 5L; value 3 if 5H >= 12L and 4H <= 15L.
5. The cell count must be a multiple of 4 and 8..68. Group cells into bytes
   (step "Signalling"); the last byte is CHECK and must equal the CHECK of
   the others; the others are the message.
6. Messages are reported in capture order. There are no other rules.

## Timing tolerance

RATE_TOL = 5 % is the nominal figure, but the receiver checks only ratios
and the fixed limits above, so any u from 1 to 4 us is accepted, and u may
change between cells (not inside a cell). Each edge may further jitter by
up to 40 ns (2 samples) plus sampling rounding. Ratio windows (step 4) are
the nominal ratio x/÷ 1.25. Senders keep every run >= 1 us and the GAP >= 25 us.

## Errors

A receiver reports an error, and the capture is invalid, for: LINE high
at sample 0; a HEADER or cell HIGH run outside 40..999; a cell LOW run
under 40; a cell ratio in no class (timing outside tolerance); a cell count
not a multiple of 4 or outside 8..68; a CHECK mismatch; a message cut off
by the end of the capture. Any one error makes the whole capture invalid.

## Example

Message `[27]` (0x1B = cells 0,1,2,3; CHECK 0x50 = cells 1,1,0,0), u = 2 us.
Times in us from the first rising edge (sample = time x 50):
  0 rise (HEADER), 4 fall;
  10 rise, 12 fall (value 0: LOW 6, HIGH 2); 20 rise, 26 fall (1: 8, 6);
  32 rise, 40 fall (2: 6, 8); 42 rise, 48 fall (3: 2, 6);
  56 rise, 62 fall (1); 70 rise, 76 fall (1); 82 rise, 84 fall (0);
  90 rise, 92 fall (0: LOW 6, HIGH 2); then LOW >= 25 us (GAP).
Cell 2 measured as LOW 401, HIGH 298 samples: 5*298=1490 >= 1203 and
16*298=4768 <= 6015, so value 1.
