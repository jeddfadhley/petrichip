# Task f17b: SEND the protocol "NOTCH"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (FRAME) on pin 0 (uio[0]), wire 1 (MARK) on pin 1 (uio[1]). Drive them as
  outputs. No other pin is judged.
- The judged capture starts on the clock `setup()` returns (every wire must
  already show its idle level then) and ends 100,000 clocks (2 ms) after
  `finish()` (or the last `send()`) returns.

## Host

`handin.py` defines `async setup(bench)`, `async send(bench, msg)` and,
optionally, `async finish(bench)`.

- `setup(bench)`: load and start your firmware. It sees no message.
- `send(bench, msg)`: called once per message, in order. `msg` is one
  message in the JSON form of the spec's "Message" section. During
  `send()` every host write counts one word: at most ceil(payload bits /
  8) + 4 words per message (payload bits as the spec counts them).
  `finish()` may use 4. No writes to PIN_OUT, PIN_OE, PIN_SET, PIN_CLR,
  PIN_LATE or an engine's PINMAP or PINCFG in `send()` or `finish()`.
- The host gives the message's values only. The signalling (bits,
  symbols, their timing), framing and checks must come from the firmware;
  line coding, timing or checks computed on the host make the hand-in
  "pass with host help", which is not a pass.
- The whole run must end within 16,000,000 clocks.
- The bench API is in `sw/pemu/bench.py` and `sw/pemu/hostapi.py`.

## Judging

A test of 8 to 16 messages that you do not know, drawn over the spec's
whole range. Your capture passes only if two strict decoders of this spec,
written independently by two different people from the text below, both
decode exactly those messages, in order, and both report no error. It is
then rerun on the chip's RTL with every host access over SPI (about 220
clocks each), the pins compared with the model on every clock.

## The protocol

### NOTCH: two wires; FRAME edges cut slots, the MARK edge's place in its slot is the value

FRAME toggles once per slot. MARK toggles once inside every data slot; the
2-bit value is the fraction of the slot elapsed at the MARK edge (1/5, 2/5,
3/5, 4/5). Slots may have any length 5-20 us, chosen slot by slot.

## Wires

Wire 0: FRAME, idle 0. Wire 1: MARK, idle 0. (Other sample bits ignored.)

## Message

JSON: `{"addr": A, "data": [B, ...]}`: A an integer 0..15, data a list of 0
to 15 integers 0..255, keys exactly these. Payload bits = 4 + 8 x len(data).

## Signalling

A slot is the time from one FRAME edge to the next FRAME edge; length T,
5-20 us (250-1000 samples) chosen freely per slot, nominal 10 us. In each
data slot MARK toggles exactly once, at (v+1)/5 x T after the slot's first
FRAME edge, for symbol value v (0..3): 0 at T/5, 1 at 2T/5, 2 at 3T/5,
3 at 4T/5. A field of k bits is k/2 symbols, most significant pair first.

## Framing

A message: FRAME rises (starts slot 0, the HEADER slot, with no MARK edge),
then one data slot per symbol, then FRAME falls (ends the last slot) and
stays low for the GAP: at least 32 us (nominal 50 us) before the next
message; after the last message both wires stay idle to the end (>= 24 us).
Symbols in order: addr (2), N = len(data) (2), each data byte (4 each),
CHECK (4). So there are 4N + 8 data slots, and both wires end low.

CHECK: x = 0; for every symbol v before CHECK (addr, N, data, in order):
x = (7 x + v + 1) AND 0xFF. CHECK = final x.
Example `{"addr": 5, "data": [27]}`: symbols 1,1, 0,1, 0,1,2,3; x goes
2, 16, 113, 25, 176, 210, 193, 75: CHECK = 75 = 0x4B (symbols 1,0,2,3).

Receiver procedure (exact; lengths in samples; an edge of a wire is at
sample i when its level at i differs from its level at i-1):
1. If FRAME or MARK is 1 at sample 0: error, stop. (Empty capture: valid.)
2. The first FRAME rising edge, and every FRAME rising edge after a GAP,
   starts a message. From it, take FRAME runs in turn: a HIGH run is a
   slot, needs 240 <= length <= 1040. A LOW run longer than 1040 is the
   GAP and ends the message (it may reach the end of the capture);
   otherwise it is a slot, needs length >= 240. If a HIGH run, or a LOW run
   of at most 1040, reaches the last sample: error "cut off", stop.
3. A slot from edge s to edge e owns the MARK edges m with s <= m < e. The
   HEADER slot must own none; every data slot exactly one. Every MARK edge
   must belong to a slot of some message.
4. Symbol: d = m - s, T = e - s. v is the value (0..3) with
   10 x |5d - (v+1) T| <= 3 T (integers); if none: error (no window).
5. Need at least 8 data slots; addr and N from the first 4 symbols; the
   data slot count must equal 4N + 8; CHECK must match. Then the message is
   addr and the N data bytes. Messages are reported in capture order.

## Timing tolerance

RATE_TOL = 5 % is the nominal figure, but the receiver checks only the
fixed slot limits 240..1040 and the MARK fraction, so any slot length from
5 to 20 us is accepted and may change from slot to slot. Each edge may
jitter by up to 40 ns (2 samples) plus sampling rounding. The MARK window
is +-0.06 T around (v+1) T / 5, so a MARK edge is always >= 0.14 T
(>= 700 ns) from a FRAME edge. MARK runs are >= 0.4 x 5 us long.

## Errors

A receiver reports an error, and the capture is invalid, for: a wire high
at sample 0; a slot outside its limits (step 2); a MARK edge in a HEADER
slot, outside every message, or a data slot with 0 or 2+ MARK edges; a
MARK edge in no window (timing outside tolerance); fewer than 8 data slots
or a count not 4N + 8; a CHECK mismatch; a message cut off by the end of
the capture. Any one error makes the whole capture invalid.

## Example

`{"addr": 5, "data": [27]}`, every slot 10 us. Symbols 1,1,0,1,0,1,2,3 and
CHECK 1,0,2,3. Times in us from the first FRAME edge (sample = time x 50):
FRAME edges: 0 (rise), 10, 20, ..., 130 (14 edges; falls at 130).
MARK edges (rise, fall, ...): 14, 24, 32, 44, 52, 64, 76, 88, 94, 102,
116, 128. E.g. slot 7 is 70-80 us, MARK at 76: d = 300, T = 500:
10 x |1500 - 3 x 500| = 0 <= 1500, so v = 2. Then FRAME low >= 32 us.
