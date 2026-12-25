# f15a TURNSTILE sender: notes

## Claimed grade: pass

The net produces all the signalling (START, TURN, DATA and CLOSING edges and
their T/A/B timing), the framing (the byte count and the gap) and the check
byte K (on the chip, see below). For each message the host writes
1. `COUNTER[nb]` (the reload register of counter 1) = N, the number of bytes
   in the message (the length is a field of the message), and
2. the N bytes, one D0_FIFO write each,

so it uses N + 1 words, under the limit of N + 4. `finish()` writes nothing.
Before writing, the host waits (free register reads of MARK and D0_CFG) until
the net is idle again: the previous message is finished, its gap is over and
the check register has been reset. Nothing is computed on the host.

## Resources (feat-safe)

| | used | limit |
|---|---|---|
| places | 27 | 32 |
| rows | 40 | 40 |
| delayed rows (`after N`, N >= 1) | 17 | 24 (slots 0-16; 2 undelayed rows also spill into timed slots 17-18) |
| counters | 3 (q: symbols left in the byte, reload 4; nb: bytes left, reload written by the host; m: init loop, reload 4) | 8 |
| channels | 2 (S = 0, msb: the byte being sent; C = 1, msb, input pin FB, **bridge**: holds the check byte) | 4 |
| pins | LINE = pin 0 (uio[0], driven low at load); FB = pin 1 (uio[1], driven, read back as the shift input of C; not judged) | |

All 40 rows are used, so there is no room left.

## How it works

- Every edge is a `LINE toggle`. The level of LINE (read back on pin 0) is
  the direction of the last START/DATA edge. 31 clocks after that edge the net
  compares the next direction bit (S's bit 7) with LINE: if they are equal it
  makes a TURN toggle at +50 (T). 41 clocks after the last edge (data or
  turn) the next bit picks A (toggle at +100) or B (toggle at +150).
- Byte boundaries (counter q == 0) are handled 11 clocks after the data
  edge: load the next byte (nb != 0), or `push C` (bridged, so K goes into
  S's own TX FIFO) and send it as the last byte, or end the message:
  a CLOSING toggle at +50 if LINE is high, then 1,200 clocks low (>= 800).
- Check byte on the chip: C is shifted left with its fill bit taken from the
  pin FB that the net drives. Rotate-left = `FB data C`, then `shift C` 4
  clocks later. XOR with the data byte: each data bit that the sender reads
  (as a token X1/X0) sets FB = C's end bit XOR that bit, then C shifts; after
  the 8 bits of a byte, C = rotl(c) ^ b. During the gap C is reset to 0x5A
  by shifting in 0,1,0,1,1,0,1,0 (a toggle loop). The token CKR serialises
  every use of C and FB.

## pncheck (`check_text(text, PRESETS["feat-safe"])`)

    states 33932, dead markings 0, pin waits 6938
    PASS 1-safety, pin-driver exclusion, counter-action exclusion,
    channel-action exclusion, deadlock freedom,
    home-state reachability (home {IDLE CI CKR})

## How I checked the waveform

- `decode.py` (in this folder) is a strict decoder written from TASK.md
  alone: first-sample check, cut-off check, grouping at gaps >= 400, odd edge
  count, the T/A/B windows, two Ts in a row, the data-edge count, check byte,
  and gaps >= 776. `.tmp/harness.py` runs the hand-in through `kit/blindkit`
  exactly like `kit/run_handin.py`, starts the capture at `bench.cycles` when
  setup() returns, and decodes.
- The `[165]` example gives exactly the edge list in TASK.md (0, 50, 150,
  200, 300, 450, ... 1350, no closing edge).
- 55+ random tests (8-16 messages, 1..15 bytes, many 1- and 15-byte ones),
  plus all-0x00, all-0xFF, 0x55, 0xAA, and 15 x 0x88 / 0x22 (the fastest
  bytes, 400 clocks each, the worst case for the host keeping the 4-byte FIFO
  filled): every one decodes to exactly the messages sent with no error.
  Every interval measured is exactly 50, 100 or 150 clocks; no faults in
  STATUS. Also run once on `--core plain` (sw/petri/model.py), same result.
- `kit/run_handin.py ... --trace` on a 12-message file: host rule OK
  (at most N+1 words per send, 0 in finish), and the trace decodes to the
  same 12 messages.
- Longest runs are about 300,000 clocks, far under 16,000,000.

## Hard, missing or unclear in the manual; decisions

- Section 13 says "no checksums", and there is no XOR. I built XOR from two
  data guards turned into places plus a driven pin read back as the shift
  input of the channel (sections 3.5, 4 rule 7, 7.1 `in PIN`). The manual
  does not say outright that `shift` may sample a pin the same net drives on
  pins 0-7; it follows from 5.1/rule 7 and works on the model.
- Section 7.3 (bridge) does not say whether a channel may push into its
  partner while that partner's TX FIFO is also fed by the host; I made sure
  the host never writes while K is pushed (the host only writes after the
  net is idle, and all N bytes are already loaded when K is pushed).
- No "TX FIFO not empty" guard exists (8.3), so the START row itself does
  the first `load`; the counter is then decremented in a separate row.
- One row allows only one counter action, which costs extra rows; with 40
  rows all used, the net is exactly at the row limit of feat-safe.
- Decided: the message length is passed by writing the counter reload
  register (allowed in send()); I count it as passing a field, not as host
  help. The gap is 1,200 clocks nominal (more is allowed); between messages
  the line is also low for as long as the host takes.
- Decided: pin FB (uio[1]) toggles during operation; TASK.md judges only
  wire 0.
- Unsure: the judged capture starting exactly at setup() return. setup()
  waits until the start-up reset of C is done, and LINE is driven low by the
  load, so the first sample is low.
