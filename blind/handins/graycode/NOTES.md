# graycode (quadrature encoder output) on PetriChip feat-safe

## Claimed grade

**pass.** The host only passes the message's two fields: the count |msg| (written
to counter 0's reload register) and the sign (one byte, 0 = +, 1 = -, pushed to
D0's TX FIFO). That is 2 host words per message (limit 6) and 0 in finish().
All edges, their order and their timing come from the net.

## Resources

- Places: 8 of 32 (IDLE, DIR, FWD, BWD, S0..S3)
- Rows: 13 of 40, of which 8 are delayed (slots 0-7), 5 immediate (slots 24-28)
- Counters: 1 (counter 0, `n`)
- Channels: 1 (D0, used only as a 1-byte "sign" mailbox; its pin is unused)
- Pins: A = 8 (uo_out[0]), B = 9 (uo_out[1]), both start `low`

## How it works

- S0..S3 hold the Gray state (position mod 4): S0=00, S1=10, S2=11, S3=01 (A,B).
- `IDLE -> DIR do load D0, reload n` takes a move once a sign byte is there.
  `DIR -> FWD/BWD` branches on bit 0 of the byte.
- Each step row, e.g. `FWD S0 -> FWD S1 when n != 0 after T-1 do A high, dec n`,
  changes exactly one pin. T = 1000 clocks = 20 us (nominal 50,000 counts/s).
  The state token is in every step row, so only one step row can fire per edge:
  A and B never change on one clock (pncheck proves pin-driver exclusion).
- `FWD/BWD -> IDLE when n == 0` ends the move after exactly n edges.
- Every edge comes T clocks after the move started or after the previous
  edge, so each state lasts at least T, also across rests between moves.
  Back to back moves give 1003 clocks at the join (3 immediate hops).
- send() waits (free reads) until D0's TX FIFO is empty, i.e. until the net has
  taken the previous move (load and reload fire together), then writes the
  reload register and pushes the sign. So the reload register never changes
  under a pending move. finish() waits for FIFO empty, then for IDLE marked.

## pncheck (check_text, feat-safe)

states 4, dead markings 0, pin waits 2. PASS: 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, mutex {S0}{S1}{S2}{S3},
mutex {IDLE DIR}{FWD}{BWD}, deadlock freedom, home-state {IDLE S0}.

## How I checked the waveform

`check.py` (in this folder) is my decoder written from TASK.md. It reads the
run_handin trace and checks: start at A=B=0 at clock 0; A and B never change on
one clock; every edge is a legal +1/-1 Gray step; the decoded step sequence
equals the messages (|m| steps with sign m, in order); every state width
>= 500 clocks; final state = sum mod 4; recording within 12,000,000 clocks.
Runs (all OK, host rule OK, 2 words per send):
- 11 hand-picked messages (1, -1, 3, -37, 255, -255, 2, -2, 1, 1, -1): 559 edges,
  widths 1000..1003.
- 39 random messages, 3906 counts in total (about the 82 ms maximum): 3.96 M clocks.
- the single message -1.
The plain Python core (`--core plain`) gives a trace identical to the C core's.

## Hard, missing or unclear; decisions

- Getting a host-provided number of up to 255 into the net: the manual
  (section 6) says a load sets the reload register, but it does not say in so
  many words that a host write to COUNTER during the run is a supported way to
  pass a count. The task rules allow COUNTER writes in send(), so I used them,
  with the FIFO-empty handshake to avoid changing the reload register under a
  pending move (section 9.5 says the COUNTER write goes to the reload register).
- Sign encoding: I decided sign-and-magnitude (sign byte 0/1, count 1..255),
  which matches the task's "sign + 8-bit count".
- Rate: I chose the nominal 20 us per state (T = 1000), not the 10 us minimum,
  for margin. The worst case total time is fine.
- The tooling note: shell heredocs could not create temp files in this sandbox;
  not a manual problem.
- Section 8.6: the automatic slot placement put the delayed rows in 0-7 as
  described; nothing in this net depends on priority.
