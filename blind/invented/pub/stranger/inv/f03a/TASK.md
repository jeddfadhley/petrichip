# Task f03a: RECEIVE the protocol "RUNTRIT"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **receive** this protocol: firmware that listens to a
sender on input pins and hands the host the messages.

## Chip and pins

- Chip clock 50 MHz; the signal is sampled once per clock.
- Wire k of the spec arrives on `ui_in[k]` (chip input pin 8 + k): wire 0 (DATA) on ui_in[0].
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

### RUNTRIT: one wire; after a START pulse every high and every low run is a trit (3 widths)

All times are in samples of 20 ns (50 MHz); "run" = maximal stretch of equal level on the wire.

## Wires

Wire 0: DATA, idle 0 (low). Push-pull, sender to receiver. One wire only.

## Message

A message is a JSON list of 1 to 15 integers, each 0..255 (bytes), e.g. `[165]` or
`[0, 255, 18]`. Payload bits = 8 x (number of bytes). A capture decodes to a JSON list
of messages in the order sent, e.g. `[[165], [1, 2]]`; an idle capture decodes to `[]`.

## Signalling

Trit widths (nominal): trit 0 = 50 (1.0 us), trit 1 = 80 (1.6 us), trit 2 = 110 (2.2 us).
START = high run of 200 (4.0 us). Inter-message GAP = low run, nominal 1000, sender minimum 500.
A frame on the wire: START (high), then trits t1, t2, ..., t2g, carried by the runs that
follow START in order: t1 low, t2 high, t3 low, ... (levels alternate, so the last trit is
on a high run), then the line goes low and stays low for at least GAP (or to the end).
Bit stream of a frame (most significant bit of each byte first): the message bytes, then
one CRC byte. Append 0, 1 or 2 zero bits to make the length a multiple of 3 (the fewest
needed). Cut into 3-bit groups, first bit = most significant: v = 4*b0 + 2*b1 + b2 (0..7).
Each group v becomes two trits in this order: first a = v div 3, then b = v mod 3.
The pair (2,2) never occurs in a valid frame.

## Framing

Before the first START and after the last frame the line is idle low (any length).
Between frames: a low run of at least 500 (sender); at most one frame per START.
CRC byte = CRC-8 over the message bytes: polynomial x^8+x^2+x+1 (0x07), initial value 0x00,
MSB first, no reflection, no final XOR. Bitwise: c = 0; for each byte d: c = c XOR d;
repeat 8 times: if c AND 0x80 then c = ((c << 1) XOR 0x07) AND 0xFF else c = (c << 1) AND 0xFF.
Worked example: CRC-8 of [0xA5] = 0x72; of [0x12, 0xAB] = 0x25.

## Timing tolerance

Sender: RATE_TOL = 3 % (all durations together), plus up to +-40 ns (2 samples) jitter per edge.
A receiver classifies every run by its length n in samples with these inclusive windows,
and must use exactly these windows (they are the definition of "inside tolerance"):
- trit 0: 42 <= n <= 58; trit 1: 70 <= n <= 90; trit 2: 98 <= n <= 122 (high or low run)
- START: high run with 180 <= n <= 220
- frame end: low run with n >= 400 (this low run is the gap, or the final idle)

## Errors

Decode the runs of the capture in order. Any error makes the whole capture invalid; a
receiver may stop at the first one (what it returns as messages then does not matter).
Empty capture: no messages, no error. If the first run is high: error.
The first run (low) is idle of any length. Then repeat, state IDLE:
1. No more runs: done (valid if no error so far).
2. The next run is high (runs alternate). If it is the last run of the capture: error
   (cut off). If its length is not in the START window: error (bad START).
3. Read the following runs one by one, in state FRAME:
   - no run left: error (cut off; e.g. capture ends inside a frame);
   - a low run with n >= 400: end of frame; go to 4;
   - a high run that is the last run of the capture: error (cut off);
   - otherwise the run's length must be in one of the three trit windows: append that
     trit; else error (timing out of tolerance). This includes low runs 123..399 and any
     START-length run inside a frame.
4. Check the frame's trits (always an even count 2g, possibly 0):
   - any pair (t2k-1, t2k) = (2,2): error;
   - bits = 3g; nbytes = floor(3g / 8); pad = 3g - 8 x nbytes. Error unless
     2 <= nbytes <= 16 and pad <= 2 and all pad bits (the last pad bits) are 0;
   - bytes = the first 8 x nbytes bits, MSB first. Error if the last byte differs from
     CRC-8 of the bytes before it.
   - Otherwise the message is those bytes before the CRC (1..15). Back to IDLE (step 1)
     with the run after the end-of-frame low run.
A capture whose last frame ends in a final low run shorter than 400 is cut off (error by 3).

## Example

Message `[165]` (0xA5). CRC-8 = 0x72. Bits: 10100101 01110010 + pad 00 =
101 001 010 111 001 000 -> v = 5,1,2,7,1,0 -> trits 1,2 0,1 0,2 2,1 0,1 0,0.
Nominal signal, times in samples from the first rising edge (t=0), run level and length:

| t    | level | length | meaning |   | t    | level | length | meaning |
|------|-------|--------|---------|---|------|-------|--------|---------|
| 0    | high  | 200    | START   |   | 680  | low   | 110    | trit 2  |
| 200  | low   | 80     | trit 1  |   | 790  | high  | 80     | trit 1  |
| 280  | high  | 110    | trit 2  |   | 870  | low   | 50     | trit 0  |
| 390  | low   | 50     | trit 0  |   | 920  | high  | 80     | trit 1  |
| 440  | high  | 80     | trit 1  |   | 1000 | low   | 50     | trit 0  |
| 520  | low   | 50     | trit 0  |   | 1050 | high  | 50     | trit 0  |
| 570  | high  | 110    | trit 2  |   | 1100 | low   | >=500  | gap/idle |

The receiver gets 12 trits (g = 6), 18 bits, nbytes = 2, pad = 2 (zeros), bytes A5 72,
CRC ok: message `[165]`.
