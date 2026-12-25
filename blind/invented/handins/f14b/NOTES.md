# f14b SEESAW sender: notes

## Claimed grade: pass

The net makes every pulse, gap, the A/B alternation, the check byte and the
end gap. The host passes only the message's values:

- `COUNTER 0` reload = n (the number of data bytes): 1 word
- n pushed into channel C's TX FIFO: 1 word. This starts the message, and
  the net loads it into C's shift register as the check's starting value
  (c = n, as the spec says)
- the n data bytes into channel D's TX FIFO: n words

That is n + 2 words per message (the limit is n + 4). finish() writes nothing.
The host computes nothing. It passes the length twice, as a counter value and
as a byte, because the net has no way to turn one into the other.

`send()` first reads `MARK` until the net is back in `IDLE`, so the previous
message (and its end gap) is fully out. Then it writes the counter, pushes up
to 4 data bytes, pushes n into C, and tops D up with `bench.send` (polls
STATUS TX-full; reads are free).

## How the net works (seesaw.pn)

- **Pulses**: `S TURN_x PDONE -> T TURN_y PULSE_x do x high` raises A or B in
  turn (a TURN token alternates). A side thread
  `PULSE_x -> PDONE after 39 do x low` ends it 40 clocks later. The next rise
  needs PDONE, so two pulses can never overlap (pncheck proves no PINCLASH).
- **Gaps**: two bit steps, high bit then low bit (data channel D is msb-first,
  so the bits come out 7-6, 5-4, ...). A step branches on `D bit1/bit0` and
  then waits 150 (high bit) or 75 (low bit) extra clocks if the bit is 1.
  After that a fixed pad (`BASE`) finishes the gap: gap = 60 + 75*s exactly.
- **Check byte on the chip**: channel C (msb-first, input pin X = pin 2, a
  bidirectional pad the net drives and reads back) holds c. For each byte
  the net first shifts C once with X = C's end bit (rotl), then for each data
  bit sets X = bit (`X high/low` with `shift D`), and a small C thread does
  `X toggle` if C's end bit is 1 (XOR), waits 3 edges for the read-back
  (manual 4, rule 7) and shifts C. After 8 bits, C = rotl(c) ^ b. When the
  byte counter reaches 0, `push C` over the **bridge** (C = channel 0 bridged
  to channel 1 = D) puts the check byte in D's TX FIFO, and the net sends it
  like a data byte. A LAST place marks it. Then comes the final A pulse, and
  `FIN -> IDLE after 3000` (E is about 3000 clocks, at least 2500).
- Byte counter: counter 0 (reload from the host). Symbols per byte:
  counter 1 (reload 3).

Timing in edges (derived, then confirmed on the model): rise at r, high-bit
row at r+1, C thread done at r+5, the low-bit row at r+7+150*b1, W marked at
r+12+75s. `W -> S after 86` and the next rise come at r+100+75s, which is a
pulse of 40 plus a gap of 60+75s. On the 4th gap of a byte the byte load
(BYTE, LD, R plus the rotate thread) takes 9 edges, so that row is
`after 79`. The final pulse row is `after 7`, which gives the same 88.

## Resources (feat-safe)

- Places: 22 of 32
- Rows: 24 of 40, 9 of them delayed (slots 0-8). The 15 immediate rows are in
  slots 24-38.
- Counters: 2 (0 = byte count, set by the host; 1 = symbols left in the byte)
- Channels: 2 (0 = C, check register, `in X msb bridge`; 1 = D, data, msb)
- Pins: 0 (A), 1 (B), 2 (X, internal loop-back for the check; it toggles,
  but it is not a judged wire)

## pncheck (check_text, feat-safe)

states 282, dead markings 0, pin waits 53. PASS on 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock
freedom and home-state reachability (home {IDLE TURN_A PDONE}).

## How I checked the waveform

- `decode.py` (in this folder) is a strict decoder I wrote from TASK.md. It
  takes runs of v = A + 2B over the capture from `bench.cycles` at the
  return of setup() to the end. It applies every error rule (first and last
  run, v=3, pulse window, pulse after pulse, the symbol windows, E, A/B
  parity, symbol count a multiple of 4 from 8 to 68, the check byte) and
  compares the result with the messages sent.
- `.tmp/test.py` ran 9 random sets of 8-16 messages (lengths 1-16, random
  bytes, all 0x00 for the fastest stream, all 0xFF) on the fast core and one
  on the plain Python core. Every set decoded exactly, with no errors. Every
  pulse is exactly 40 and every gap exactly 60/135/210/285. The shortest E
  between messages was 4021.
- The worked example [18, 196] gives rising edges at A 0, B 100, A 275, ...,
  A 2250, with the last fall at 2290: identical to TASK.md.
- `kit/run_handin.py f14b` with 20 messages (lengths 1 and 16, 0x00 and 0xFF
  included) and `--tail 100000 --max 16000000`: host rule OK, 373,554 clocks,
  decoded MATCH.

## Hard, missing or unclear in the manual; decisions

- Section 13 says "no checksums", and there is no arithmetic. The check is
  built from a loop-back shift register (channel input = a pin the net
  drives, manual 5.1 and 4 rule 7) plus `toggle` for XOR. The manual never
  says outright that a channel's `in` pin may be a pin the net drives itself.
  I relied on 5.1 (pins 0-7 are one pad) and on the bench (pins 0-7 read
  the chip's own drive).
- The bridge (7.3) carries the check register into the data FIFO. The manual
  warns that a host write at the same edge is dropped. My host writes nothing
  to D after the last data byte until the net is IDLE again, so this cannot
  happen.
- Decision: passing n (the length) as a counter reload and as a byte counts
  as "the message's values only". The length is a field of the JSON message,
  and the net does the whole check computation itself. If a judge counted
  the length byte as host help, it would be the only case. It is not a
  computed check, coding or timing value.
- Decision: E is about 3000 clocks (the spec asks for at least 2500 idle
  from the sender) plus however long the host takes to start the next
  message.
- Section 3.5 and 7.3 do not say exactly on which edge a bridged byte can be
  `load`ed. I only rely on the next edge, and the model confirms it.
- Host speed: on a run of 0x00 bytes, the net uses a byte every 400 clocks,
  and `bench.send` costs about 400 clocks per byte (a STATUS read and a
  write). It keeps up because the FIFO starts full (4 bytes), plus the byte
  in the register. Tested with 16 zero bytes.
