# CEC initiator on PetriChip (feat-safe): notes

## Grade claimed: **pass**

The net makes every bit and every time on the line: start bit, the 8
information bits of each block, EOM, the ACK bit (always sent as a 1), and the
signal free time before each frame. The host only passes the message's fields:
- `len(data)` as one write to the reload register of counter `nb` (COUNTER+2),
- `src` and `dst` as two separate bytes, exactly as given, into D0's TX FIFO.
  The net drops their high nibble (4 shifts) and sends the low 4 bits of each,
  so the host does not even pack the header byte,
- the data bytes as given.

That is `len(data) + 3` host words per message (limit `len(data) + 5`), and 0
in finish(). send() first waits (with free reads) until D0's TX FIFO is empty,
so the previous frame has already loaded its first byte and taken its `nb`
reload, and then writes. finish() waits (reads only) until the FIFO is empty and
the net is back in `GAP` or `IDLE`, which happens one bit period after the last
ACK bit's falling edge.

## Resources (feat-safe)

| Item | Used | Of |
|---|---|---|
| Places | 24 | 32 |
| Rows | 30 | 40 |
| Delayed rows (`after N`) | 10 | 24 timed slots. 3 undelayed rows spill into timed slots 10-12; no correctness depends on priority (all rows out of one place have exclusive guards) |
| Counters | 4: `h` (4, header nibble), `n` (8, data bits), `nb` (host-written byte count), `g` (18, gap ticks) | 8 |
| Channels | 1: D0, msb first (input pin unused) | 4 |
| Pins | uio 0 (`CEC`), only `low` / `release`, starts `z` | |

## Timing (clocks at 50 MHz, from the net's constants; measured in the trace)

- start bit: low 185,000 (3.70 ms), period 225,000 (4.50 ms)
- logical 1: low 30,000 (0.60 ms); logical 0: low 75,000 (1.50 ms)
- bit period 120,000 (2.40 ms); 120,001 after the EOM hop and 120,008 at the
  header nibble change (the dst load and 4-bit skip take ~8 clocks), all far
  inside 2.05-2.75 ms
- ACK falling edge to next start bit: 1,020,002 clocks (20.4 ms >= 19.2 ms)
- first start bit at clock ~949,000 (19.0 ms >= 12 ms after clock 0)
- the line is released when idle, and before the net is loaded (pin 0 `z`).
- The net never reads the line, so a follower's ACK pulse (low until 1.5 ms)
  cannot change the timing: the next fall is at 2.4 ms in any case.

## pncheck (check_text, PRESETS["feat-safe"])

states 115, dead markings 0, pin waits 10. PASS for 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock freedom
and home-state reachability (`home {GAP}`).

## How I checked the waveform

`check_cec.py` (in this folder) runs handin.py through kit/blindkit.run (the
judge's host-word rule) on the bench, records pin 0, and decodes it with a CEC
decoder written from TASK.md: it finds the start bit by its low time, reads
blocks of 10 bits, stops at EOM = 1, compares the bytes with
`(src<<4|dst), data...`, and checks every limit of TASK.md (start low and
period, bit low times, every bit period including after an ACK, 19.2 ms from
ACK fall to next start, 12 ms before the first frame, at most 16 blocks).
With `--follower` it adds a follower model on the line that pulls the ACK bit
low until 1.5 ms after its fall for directly addressed frames, and checks the
decoded ACKs are 0 for direct frames and 1 for broadcast.

Results: seeds 1-4 (8-10 random messages each, lengths 0-15, broadcasts
included) all OK without the follower; seed 7 (4 messages, three of them 15 or
nearly 15 bytes) OK with the follower. kit/run_handin.py on 4 messages (the
TASK.md example, a polling message, a 15-byte frame from src 15, a 1-byte frame)
reports "host rule: OK", and its trace decodes with no error to the expected
bytes. Runs used 19-47% of the 195,950,000-clock cap.

## Hard, missing or unclear in the manual

- Section 13 says a delay is at most 65,536 clocks (1.3 ms). Every CEC time
  except the 1-bit low time is longer, so I chained 2-3 delayed rows per phase,
  and used a counter loop (sec. 6) for the 20 ms gap. That worked as described.
- Section 8.6: with more than 16 undelayed rows, the extras spill into timed
  slots. 19 of my rows are undelayed. I made sure no conflict depends on
  priority instead of pinning slots with `@`.
- Section 7.2 warns that `CH empty` cannot mark where a message ends. So I
  used the counter reload register (writable in send() by the task rules) for
  the byte count. The manual does not say when a host COUNTER write lands
  relative to a `reload` at the same edge. I avoided the case: the host writes
  only while the FIFO is empty, which is long before the next frame's `reload`.
- The manual does not say what `shift` fills from when the channel's `in` pin is
  the line the net drives. It does not matter here: the filled bits are never
  sent.
- Decided, not sure: whether packing `src<<4|dst` on the host would count as
  "protocol work". I avoided the question by sending src and dst as given. That
  costs 4 rows and 3 places for the nibble skip.
- Decided: no arbitration or line-free check before the start bit, and no
  reading of the ACK. TASK.md says every block is acknowledged and nothing is
  retransmitted.
