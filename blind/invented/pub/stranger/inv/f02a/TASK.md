# Task f02a: RECEIVE the protocol "HEXPAIR"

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

### HEXPAIR: one-wire 6-position PPM, slots read in pairs as 5-bit symbols

All times are in samples of 20 ns (50 MHz). An *edge* of a wire is a sample
index i (i >= 1) whose level differs from sample i-1; a duration is the
difference of two edge indices. A *pulse* is a high run: rising edge to the
next falling edge; its time is its rising edge, its width falling - rising.

## Wires

Wire 0: LINE, idle 0. (One wire. A receiver reads bit 0 of each sample only.)

## Message

A JSON list of 1 to 25 integers, each 0..31 ("symbols"), e.g. `[7, 20]`.
Payload bits = 5 x (number of symbols); at most 125.

## Signalling

Every pulse is nominally 40 samples (800 ns) wide. Time is divided into
slots of 600 samples; a slot holds exactly one pulse, whose rising edge lies
at one of 6 positions p = 0..5, i.e. 100 x p samples after the slot start.
Slots are taken in pairs (first slot position a, second b): pair code
C = 6a + b, 0..35. C 0..31 is a symbol; C = 35 (a=5, b=5) is END;
C 32, 33, 34 are reserved (never sent).
Receiver rule (this decides positions, never an absolute grid): with the
previous pulse at position a, the interval m between the two rising edges
is nominally 100 x k with k = 6 + b - a (1..11). m belongs to the k in
1..11 with |m - 100k| <= 4k + 6 (windows never overlap) (e.g. k=1: 90..110, k=6: 570..630, k=11: 1050..1150).
Then b = a + k - 6, which must be 0..5. Any other m is an error.

## Framing

A message is: LEAD pulse (position 0 of the slot just before the first
slot), then pairs: one pair per symbol in order, the CHECK symbol pair, the
END pair. So rising edges of a message with n symbols: 1 + 2(n + 2).
- When no message is open, the next rising edge is the LEAD of a new
  message (its position a is 0 for the interval rule above).
- Inside a message, every next rising edge is the next slot; pairs are
  formed in arrival order (slot 1+2, 3+4, ...). The pair that decodes to
  END closes the message. Between END and the following rising edge (the
  next LEAD) there must be at least 3000 samples (60 us); senders use about
  5000. There is no upper limit on the gap and no limit before the first LEAD.
- Before END there must be 2..26 symbols; the last one is CHECK, the
  others are the message.
CHECK = CRC-5 over the message symbols, polynomial x^5+x^2+1, register
start 31, no final XOR, each symbol fed bit 4 (MSB) first:
    c = 31
    for each symbol d, for bit = 4, 3, 2, 1, 0:
        f = ((c >> 4) XOR (d >> bit)) AND 1
        c = (c << 1) AND 31;  if f == 1: c = c XOR 5
    CHECK = c
Worked example, symbols [7, 20]: after 7 (bits 00111) c goes 11011,
10011, 00110, 01001, 10111; after 20 (bits 10100) c goes 01110, 11100,
11000, 10101, 01111. CHECK = 15. For [7] alone CHECK = 23.

## Timing tolerance

RATE_TOL = 3 %: a sender's durations may all be scaled by 0.97..1.03, and
each edge may further be off by up to 2 samples (40 ns). A receiver accepts
exactly: pulse widths 33..47 samples; intervals inside the windows above;
gaps >= 3000. Nothing else is checked (low-run lengths follow from these).

## Errors

The capture is valid only if none of these occurs anywhere; otherwise the
receiver reports an error (messages it returns then do not matter):
1. The capture's first sample has LINE high (not idle at the start).
2. The capture's last sample has LINE high (a pulse cut off).
3. Any pulse width outside 33..47.
4. Inside a message, an interval m in no window, or b outside 0..5.
5. A reserved pair code 32..34.
6. Fewer than 2 or more than 26 symbols before END.
7. CHECK differs from the CRC-5 of the message symbols.
8. A rising edge less than 3000 samples after the END rising edge.
9. The capture ends while a message is open (no END yet): cut off.
An all-idle capture is valid and has no messages.

## Example

Message `[7, 20]`: CHECK 15, codes 7, 20, 15, 35 -> positions
(1,1) (3,2) (2,3) (5,5). Nominal rising edges, relative to LEAD at t=0
(each pulse falls 40 samples later):
    t:     0   700  1300  2100  2600  3200  3900  4700  5300
    what: LEAD  a=1  b=1  a=3   b=2   a=2   b=3   a=5   b=5
    m:      -   700   600   800   500   600   700   800   600
    k:      -     7     6     8     5     6     7     8     6
Line rises at t, falls at t+40; before t=0 and after 5340 it is low.
Receiver: 7 is the code 6*1+1; 20 = 6*3+2; 15 = 6*2+3; 35 = END.
Returned JSON: `[[7, 20]]` for a capture holding just this message (a
decoder returns the list of messages in capture order).
