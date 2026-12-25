# CAN (Classical CAN) transmitter: notes

## Claimed grade

**Pass with host help.** Every message goes out as one correct frame, base and
extended, data and remote. The waveform comes entirely from the net:
SOF, CRC-15, bit stuffing (including the stuff bit after the CRC), CRC
delimiter, released ACK slot, ACK delimiter, EOF, intermission, and every bit
time (exactly 100 clocks).

What the host computes (handin.py), and why I call it "host help":

- It writes the message's fields in wire order after SOF, MSB first, as bytes,
  with zero padding at the end. Base: ID[10:0] RTR IDE r0 DLC data. Extended:
  ID[28:18] SRR IDE ID[17:0] RTR r1 r0 DLC data. This means the host also
  writes the **fixed bits SRR=1, IDE (the ext field), r1=0, r0=0**, and
  DLC = len(data). The net has no rows left to splice constant bits between
  fields (38 of 40 rows are used), so the host places them. This is field
  layout, not line coding, CRC or timing. It is still more than "pass the
  fields as given", so I do not claim a plain pass.
- It writes one counter reload register (COUNTER 2, `nb`) with the number of
  those bits minus one (17 + 8n base, 37 + 8n extended). The net needs it to
  know where the data ends, because FIFO-empty cannot mark the end of a
  message (manual 7.2).

Host words per message: 1 + 3 + n (base) or 1 + 5 + n (extended), against
the limits 7 + n and 9 + n. finish() writes nothing. In send() the host
writes only D0_FIFO and COUNTER+2; everything else is reads.

## Resources (feat-safe)

| Item | Used | Of |
|---|---|---|
| Places | 29 | 32 |
| Rows | 38 | 40 |
| Delayed rows (`after` ≥ 1) | 11 | 24 timed slots (22 timed slots taken: 11 undelayed rows spill in, §8.6) |
| Counters | 7 (r, k, nb, cc, ct, ca, cb) | 8 |
| Channels | 3 (D = 0 frame bits, A = 1 and B = 2 the CRC ring) | 4 |
| Pins | uio 0 = CAN bus; uio 1 and 2 = internal CRC ring wires (driven push-pull, they toggle on the pads) | |

No row depends on slot priority. Rows that share an IN place have conditions
that exclude each other, or fire on different clocks (the tap toggles fire on
clocks ≡ 0 mod 4 after the send, the ring passes on clocks ≡ 3).

## How the net works (can_tx.pn)

- **Bit clock.** `TK -> TK2 GO after 97`, `TK2 -> TK when not GO`: one GO token
  every 100 clocks. Every bus change happens on the edge after a GO, so every
  bit is exactly 100 clocks.
- **Per GO** (place WK): a stuff bit if counter `r == 0` (opposite of the bus
  level, read back on pin 0). Otherwise the next bit with `W od D` (frame
  bits) or `W od A` (CRC bits), or the start of the trailer.
- **Stuffing.** Each sent bit does `dec r`. Two watcher rows `reload r` (4) on
  every rise or fall of the bus, so a change, and so also a stuff bit, starts a
  new run of 1. Watcher and send rows share place L, so their counter actions
  cannot clash.
- **CRC.** The 15-bit register lives in an 18-slot ring:
  A(8) -> pin PA -> B(8) -> pin PB -> A. A pass is `PA data A, shift A` plus
  `PB data B, shift B`, every 4 clocks. Each frame bit does 19 passes; 19 ≡ 1
  mod 18, so the layout lines up again after every step. nxt = bit XOR c14 is
  found by reading the bus back (pin 0 holds the bit just sent) against A's end
  bit (c14). When nxt = 1, a chain of 7 timed rows toggles PA one clock after
  pass offsets 1, 5, 7, 8, 11, 12, 15 (the generator 0x4599 in this layout).
  Offset 0 writes 0, so the three spare slots stay 0. A's end bit is c14 at
  the start of every step, so the CRC is sent with `W od A`. Sending it runs
  the same step with bit = c14 (nxt = 0), which shifts zeros in: the ring is
  all zero after every frame, ready for the next one. I proved the scheme in
  Python first (.tmp/ringsim.py) against a bit-serial CRC-15 on random bit
  strings.
- **Counts.** `k` gives 8 bits per byte (load the next byte). `nb` (the host's
  count) gives the frame bits. `cc` = 15 CRC bits. `ct` = trailer.
- **Trailer.** On the GO after the last CRC bit (or after the stuff bit that
  follows it), the bus is released for 14 bit times: CRC delimiter, ACK, ACK
  delimiter, EOF (7) and 4 bits of intermission. Then IDLE starts the next SOF
  on the next GO once a byte waits. That is one bit more than the minimum of 3,
  as a margin.
- **Host ordering.** send() first waits (reads only) until D's TX FIFO is
  empty. Then the previous frame has loaded all its bytes and has already
  taken its count from the `nb` reload register, so the new count cannot
  overwrite it. The next frame still follows back to back (the tail of a frame
  is ≥ 36 bits long, much longer than 6 host writes).

## What pncheck says

`check_text(text, PRESETS["feat-safe"])` on can_tx.pn exactly as handed in:
states 1,021,644, dead markings 0, pin waits 115. **Every check PASS**:
1-safety, pin-driver exclusion, counter-action exclusion, channel-action
exclusion, deadlock freedom, and home-state reachability (home {TK IDLE L PM},
the initial marking). It takes about 150 s.

An earlier version FAILed 1-safety on place NXD. On the chip exactly one of
the four NX rows always fires, but that was not structural. I fixed it
structurally: the NX rows and the end of the tap chain produce TDONE, and the
end-of-step join waits for it. The timing did not change.

## How I checked the waveform

- `.tmp/check.py SEED N [edge] [peer]` makes random messages (base and
  extended, data and remote, 0 to 8 bytes, plus edge cases: all-zero and
  all-one IDs and data, the largest IDs, remote frames). It runs the hand-in
  (kit/run_handin.py, or my peer runner) and decodes pin 0 from the trace
  with a decoder I wrote from TASK.md, not from the net. The decoder checks:
  bus recessive at start; ≥ 11 idle bits before the first SOF; every edge
  inside a frame exactly on the 100-clock grid from SOF; stuff bits present and
  of the right value (including the one after the CRC); SOF, SRR, r1, r0; the
  CRC equal to CRC-15 of the unstuffed bits; DLC; the 10 bits after the CRC
  (delimiter, ACK, delimiter, EOF) recessive except the ACK slot; ≥ 3 bits
  intermission; no rising edge after a frame. It also checks that the decoded
  frames equal the messages, in order, each once.
- `.tmp/run_peer.py` is the same flow as run_handin with a CAN receiver on
  pin 0. It hard-syncs on SOF, resyncs on every recessive-to-dominant edge,
  samples at 75 %, destuffs, checks the CRC, and drives the ACK slot dominant
  for one bit. It ACKed every frame (for example 40/40, 50/50), and the net
  behaves the same with the ACK present.
- Runs: seeds 1-5, 7-9, 11, 21-23, 41, 42 and 51-54, about 700 messages in
  total, 35+ of them with a stuff bit right after the CRC. Of these, 270
  messages (seeds 41, 42, 51-54) ran on the final net, after the TDONE change;
  the rest ran on the net before it, whose timing is the same. All decode
  correctly with no timing errors. The host rule printed by the runner: OK.
- `--core plain` (Python model) and the default C core gave byte-identical
  traces.

## What was hard, missing or unclear in the manual

- **No XOR, no arithmetic (§13).** CRC-15 is the whole difficulty. The manual
  gives no pattern for it. The way in was to treat a channel fed from a pin
  that the net itself drives as a ring. Sections 3.5 and 4 (rules 6 and 7)
  imply, but never say, that a pin between two `shift` rows run every ≥ 3
  clocks acts as one extra storage slot (A + pin = 9 slots). I worked it out
  from rule 6 and checked it in the model.
- **§3.6 lean clash.** `data` plus `toggle` on one pin at one edge gives a
  toggle of the *old* output, not data XOR 1. So the toggle has to come one
  clock after the copy, which makes passes 4 clocks instead of 3.
- **§7.2 / §9.5 counter reload written by the host while running.** The
  manual does not say when a host COUNTER write may land relative to a
  `reload` by a row. I avoided the race on the host side (wait for TX empty).
- **§8.6 slot spill.** With 27 undelayed rows, 11 of them land in timed slots
  and outrank the rest. I made sure no behaviour depends on priority, rather
  than pinning rows with `@`.
- **§9.3 pncheck.** The loose model needs structural joins, or it reports
  1-safety false alarms for threads that the timing keeps in step. That is as
  the manual says, but it shaped the net (place TDONE).
- **§5.1 pins 1-7 as internal wires.** The manual says nothing on whether a
  net may use spare uio pads as internal wires. TASK.md only constrains pin 0.
  I decided that driving uio 1 and 2 push-pull is allowed (no rule against it,
  and they are not the bus). If the judge required those pads to stay still,
  the CRC would not fit.
- **Unsure decision:** treating the host's placement of the fixed SRR/IDE/r0/r1
  bits as "host help" rather than a plain pass. I chose the lower claim to be
  safe.
