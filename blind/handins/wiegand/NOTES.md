# Wiegand reader on PetriChip (feat-safe, 50 MHz)

## Claimed grade: pass

The host passes only the message's fields: it writes F (26 or 34) as given into
counter 0's reload register, then pushes FC (1 byte for F=26, 2 bytes high
first for F=34), CN high byte, CN low byte into channel 0's TX FIFO. That is
4 host words for F=26 (limit 7) and 5 for F=34 (limit 8). finish() writes
nothing. The net does all protocol work: both parity bits, bit order, line
choice, pulse width, pulse interval and the idle gap between frames.
setup() calls `bench.reset(start_high=True)` and loads the net; D0 and D1 are
declared `high`, so both lines stay high from clock 0.

## How the net works (wiegand.pn)

1. **Pre-pass** (immediate rows, takes a few hundred clocks, no pin activity).
   Each byte is `load`ed into channel CA (msb first, `bridge`) and at once
   `push`ed, still unchanged, into CB's TX FIFO (bridge, manual 7.3). Then it is
   shifted out bit by bit. Over the first (F-2)/2 data bits a parity flag (places
   PZ/PO) toggles on every 1. Counter c is reloaded with F and decremented twice
   per bit after two initial decrements, so it counts exactly (F-2)/2 = 12 or 16
   bits. A second pass with the same count (place FLAG, no parity) moves the
   remaining bytes. Bytes are counted (counter b = 8 per byte), so the net never
   relies on `empty` and simply waits if a host byte is late.
2. **Transmit.** Bit 1 = the flag (even parity of the first half). Then the F-2
   data bits from CB, msb first: a 1 is a low pulse on D1 only, a 0 is a low pulse
   on D0 only. The flag keeps toggling over all data bits, so at the end it holds
   the parity of the second half. The last bit is its complement (odd parity).
   c (reloaded with F) counts the data bits and b counts bits per byte.
3. **Timing.** The pulse lasts W = 2500 clocks (50 us). The high time is split
   into two delayed rows (48750 + 48749 clocks) because one DELAY is at most 65535.
   Leading edge to leading edge is 100000 clocks (2 ms), or 100001 where a byte
   boundary adds one immediate hop.
4. **Gap.** After the last pulse a counter loop waits 52 x 1 ms, then the net
   returns to IDLE. In send() the host waits (free MARK reads) until IDLE is
   marked before it writes the next message, so the F reload register is never
   changed while a frame is in progress. finish() waits for IDLE too.

## Resources

- Places: 23 of 32 (IDLE L1 R1 R2 A B C NB FLAG PZ PO TX0 TX1 TX2 PLOW GAP G2 CHK
  DB DLOW LASTP LLOW IGAP).
- Rows: 33 of 40. 7 are delayed (PLOW->GAP, GAP->G2, G2->DB, G2->CHK,
  DLOW->GAP, LLOW->IGAP, IGAP->IGAP). There are 26 undelayed rows, so 10 of them
  spill into timed slots (manual 8.6). No correctness depends on priority: every
  pair of rows that share an IN place has exclusive guards, and pncheck ignores
  priority.
- Counters: 3. c = 0 (reload written by the host = F), b = 1 (reload 8),
  g = 2 (reload 52).
- Channels: 2. CA = 0 (msb, bridge to 1) and CB = 1 (msb). No pin input is used.
- Pins: D0 = 8 (uo_out[0]), D1 = 9 (uo_out[1]), both start `high`.

## pncheck (check_text on PRESETS["feat-safe"])

states 545, dead markings 0, pin waits 142. All PASS: 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock freedom,
home-state reachability ({IDLE PZ}).

## How I checked the waveform

I wrote a checker from TASK.md (`.tmp/check.py`, scratch, not part of the
hand-in). It reads the `--trace` file and checks:
- both lines high at clock 0 and at the end, and never both low;
- each pulse width is between 20 and 100 us;
- Tpi in a frame is between 200 us and 20 ms;
- a gap over 20 ms is a frame boundary, and its idle time is at least 50 ms;
- the tail idle is at least 50 ms;
- one frame per message, in order;
- each frame's bits equal the expected bits, computed independently (parities
  from TASK.md). Its encoder reproduces the TASK.md example
  `1 00010010 0001001000110100 1`.

Runs with `kit/run_handin.py --preset feat-safe --tail 2500000 --max 150000000`:
- 4 sets of 10 messages on the fast core: TASK.md's example, all-zero and
  all-ones in both formats, and random mixes of 26 and 34;
- 10 x 34-bit messages (the worst case): 61.7 M clocks, under the 150 M cap;
- 2 messages on `--core plain` (model.py itself).

All passed my checker with no errors. Pulse width is exactly 2500 clocks, Tpi
100000-100001 clocks, minimum idle between frames about 2.62 M clocks (52.3 ms),
and the first pulse is at clock about 50,600. The host rule is OK in every run.

## Hard, missing or unclear in the manual; decisions

- Parity: section 13 says "no checksums", and no pattern computes a parity that
  must be sent *before* its data bits. The solution, push the byte through the
  bridge before shifting it (3.5: actions use the old values, 7.3), is not shown
  anywhere. I inferred that `push` copies the register unchanged from 3.5 and
  7.3, and checked it on the model.
- Counting (F-2)/2 bits with a counter that only compares with 0 (section 6)
  needs the double-decrement trick. Halving is not covered.
- Section 9.5 / 6: the manual does not say whether the host may rewrite a
  `COUNTER` reload register while the net runs, or when a `reload` sees it. I
  only write it while the net is idle in IDLE, before the first byte lands.
- Decision (unsure): writing F (26 or 34) as given into a counter reload
  register counts as passing a field as given, not as protocol work. The host
  splits FC into 1 or 2 bytes depending on F; I took that as "split into bytes
  as you like".
- Section 8.6: with more than 16 undelayed rows, the spill into timed slots is
  explained well. I made sure no row depends on priority.
- `asm.assemble_full(...).symbols["places"]` has 32 entries (it is padded), not
  the number declared. This is minor and not documented in 9.1.
- Pins 10-14 also start high (start_high) and go low when load() writes PIN_OUT
  (5.3). TASK.md only names pins 8 and 9, so I left them alone.
