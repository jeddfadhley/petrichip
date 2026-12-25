# SWIM host (WOTF) on PetriChip, feat-safe

## Claimed grade: pass

Every bit on the wire comes from the net, including the constant WOTF command
frame (0b010 and its parity), the start bits, the parity of every byte frame
(computed by the net with two places PE/PO) and the entry sequence. The host
only passes the message's fields:

- one write of N = len(D) to counter `c`'s reload register (the counter that
  counts the data frames of the message), then
- the bytes N, A[23:16], A[15:8], A[7:0], D[0..N-1] into D0's TX FIFO.

That is N + 5 host words per message (limit N + 7); finish() writes nothing
(it only reads MARK and D0_CFG until the net is idle with an empty FIFO).
setup() only loads the net. Splitting the address into bytes is the only
"work" on the host; TASK.md allows splitting fields into bytes.

Why the reload write is safe without waiting: the net copies the reload
register (`reload c`) in the row that starts the command frame, and that row
needs this message's N byte (it pre-loads it with `load D`), which the host
pushes after the reload write. The previous message's copy has already
happened when send() is called, because its 5 or more bytes cannot all have
fit in the 4-byte FIFO before its first byte (N) was taken.

## Resources (feat-safe)

- places: 26 of 32
- rows: 37 of 40; delayed rows: 17 of 24 (the 20 undelayed rows overflow the
  16 immediate slots, so 4 of them sit in timed slots; the net does not
  depend on priority, and pncheck, which ignores priority, passes)
- counters: 5 of 8 (k entry pulses, n bits of a byte, m command bits,
  c data frames = N from the host, a address frames)
- channels: 1 of 4 (D0, msb first, input pin 0; only `load`, `shift` for the
  bit-advance, data guards `bit1`/`bit0`)
- pins: engine pin 0 = uio[0], declared `z`, only `low` and `release` (open drain)

## Timing (chip clocks, 50 MHz)

- Entry: low 1000 (>= 800), then 4 x (release 25000, low 25000), 4 x
  (release 12500, low 12500), release. Exact on the model.
- Sync: the net waits for the target's fall, then its rise, then starts the
  first frame 44 clocks after the end of the sync frame (>= 12).
- Bit: 138 clocks (22 SWIM clocks = 137.5, rounded up). 0 = low 125, high 13;
  1 = low 13, high 125. Every bit starts with a fall at t; the branch rows at
  t+13 release for a 1 (and test/shift the channel's end bit and toggle the
  parity place); every bit is released at t+125; the next bit falls at t+138.
- After the parity bit the line is released and the net waits for the
  acknowledge's falling edge; the next start bit falls 142-143 clocks after
  the acknowledge's fall (>= 131).
- Timeouts (never taken with a working target): if no sync frame within
  20000 clocks, or no acknowledge within 600 clocks of waiting for it, the net
  goes on as if it had come. This keeps the net from hanging (it also lets
  kit/run_handin.py, which has no target, finish).

## pncheck (check_text, PRESETS["feat-safe"])

    states 420, dead markings 0, pin waits 81
    PASS 1-safety, pin-driver exclusion, counter-action exclusion,
         channel-action exclusion, deadlock freedom,
         home-state reachability: home {IDLE PE}

## How I checked the waveform

- `check_swim.py` (in this folder) runs handin.py through kit/blindkit.run
  (the judge's host-word rule) with an STM8 target model on pin 0 written from
  TASK.md: it waits for the entry sequence, sends the sync frame 500 clocks
  after the release (800 low), decodes the host's bits (1 if low < 11 SWIM
  clocks), and acknowledges 138 clocks after each parity fall (or 12 after the
  rise), ACK if start bit, parity and command are right, else NACK.
- It records on every clock who pulls the line (chip drive from the pad
  enables, target separately) and checks: entry low >= 800, every entry half
  within 5 %, no host pull during sync or acknowledges, first start >= 12
  after sync end, every bit's low 119..131 or 12..13 and its high part
  (except the parity bit) the complement, next frame >= 131 after the ack
  fall, no NACK, and decodes the frames back to messages and compares them
  with what was sent (command 0b010 + N + 3 address bytes + N data bytes).
- Runs: the TASK.md example, N = 1, 255 (all of range(255)), 0xFF data,
  address 0 and 0xFFFFFF, and 6 random sets of 12 messages (N from 1 to 255):
  all waveform OK, 0 NACKs, no faults. Also with the target's acknowledge at
  137 and 139 clocks and the sync 480 clocks after entry: OK.
- I checked that the checker fails mutated nets (ack gap too short, a 0 bit's
  low of 133, 1 kHz halves of 26500): it reported each.
- kit/run_handin.py with a 2-byte and a 255-byte message: host rule OK
  (7 of 9 and 260 of 262 words). Without a target there it runs on the
  timeouts.

## Hard, missing or unclear in the manual; decisions

- Section 7.2/3.1: there is no "TX FIFO not empty" guard, only `empty`. To
  start the command frame only once a message exists, I made the command
  start row `load` the N byte early (rule 6) and the N frame uses the
  register as already loaded.
- Section 6/9.3: the manual says counters reload from a register the net
  sets, and lists host writes pncheck ignores (TOKEN_SET, TOKEN_CLR, MARK) but
  not COUNTER reload writes. pncheck explores with the reload value written in
  the net (1 for `c`), so the run with N from the host is covered by the model
  tests, not by pncheck.
- Section 4 rule 7 / 5.2: whether my own release could look like a `fall` to
  an edge guard. It cannot (a release is a rise); the wait-for-ack place is
  entered after the parity bit's low, so its own fall is long past.
- Section 8.6: with more than 16 undelayed rows some spill into timed slots;
  clear in the manual. I kept the net priority-free instead of pinning slots.
- Not stated by the manual or the kit: kit/run_handin.py has no target model,
  so a protocol that needs replies cannot be checked with it alone; I wrote
  my own target (check_swim.py).
- Decided, unsure: bit length 138 rather than alternating 137/138 (all parts
  are inside the limits either way); entry low 1000 clocks; gap after ack
  ~142 clocks; the timeouts above. The sync gap and ack gap are measured from
  the edges the net sees (2-3 clocks of synchroniser delay included).
