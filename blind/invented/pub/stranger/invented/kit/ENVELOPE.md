# The envelope: what every invented protocol must fit

Your protocol will be built by other people, on hardware you know nothing
about, from your SPEC.md alone. These limits are the same for every
protocol in the round; `kit/selftest.py` checks the mechanical ones.

## Wires and levels

- 1 to 4 wires. Every wire is driven by the sender only (push-pull, one
  direction, no shared or open-drain lines). The receiver never answers.
- Logic levels 0 and 1. Each wire has an idle level, which it shows before
  the first message, between messages if the spec says so, and after the
  last.

## Time

- Captures are sampled at 50 MHz: one sample every 20 ns. Your encoder
  produces samples at that rate.
- No wire changes twice within 500 ns (25 samples), at any timing the spec
  allows.
- Every duration in the spec has a nominal value and a tolerance. The
  sender's timing may be off: **all durations together** by up to
  `RATE_TOL` (at least 2 %, your choice above that), and **each edge** by a
  further jitter of at least 40 ns (2 samples). A receiver must accept
  anything inside the tolerance and the spec must say what is outside it.
- Where the spec relates edges on different wires (setup or hold, say),
  the margin is at least 200 ns.

## Messages

- A message is what the sender's user wants to carry: values, not wire
  bits. The spec defines its JSON form exactly (for example
  `{"addr": 5, "data": [1, 2, 3]}` or `[12, 200]`), so that every
  receiver returns the same thing.
- At most 128 payload bits per message. A test sends 8 to 16 messages.
- The whole test signal (8 to 16 messages with their gaps) fits in
  4,000,000 samples (80 ms).

## Errors

The spec must say what a receiver reports as an error, at least: timing
outside the tolerance, a check that fails (if the protocol has one), and a
message cut off at the end of the capture. A capture is valid only if the
receiver reports no error at all.

## Novelty

The protocol must not be an existing one, or an existing one with only its
constants changed (rates, polarity, bit order, field widths, check
polynomial or seed, preamble value). Name the nearest known protocols in
NOTES.md and say how yours differs. A reviewer will check this, and a
near-copy is dropped from the round.
