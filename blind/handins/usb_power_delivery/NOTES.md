# USB Power Delivery BMC transmitter: notes

## Claimed grade

**Pass with host help.** The host computes the **CRC-32** (IEEE 802.3, `zlib.crc32`) over the
header and data-object bytes and pushes its 4 bytes after the message bytes. Everything else comes
from the net: the preamble, SOP (3 x Sync-1 + Sync-2), the 4b5b coding of every nibble (header, data
and CRC), the EOP, the BMC bit timing, the trailing edge, driving CC low after it, and the
inter-frame gap. The manual's section 13 says the chip has "no checksums", and a serial CRC-32
needs 32 bits of state with 14 XOR taps. That does not fit in 40 rows next to the encoder.

Host words per message: 2 (header) + 4 x len(data) + 4 (CRC) = ceil(payload bits / 8) + 4, which is
exactly the limit. finish() writes nothing. All writes go to D0_FIFO.

The host also paces the messages. At the start of send() (and in finish()) it polls MARK until the
net is back in `IDLE`. Reads are free and it writes nothing while it waits. This matters because the
net ends a frame when channel 0's TX FIFO is empty at a byte boundary (`B empty`). There is no
spare host word to send a length. The next message's bytes must therefore not arrive before the
current frame has taken its EOP branch. Within a message `bench.send` keeps the 4-byte FIFO topped up:
a refill takes about 400 clocks and the net needs the next byte about 1,670 clocks (10 UI) after it
loads the previous one. So the FIFO is never empty before the real end. This is a timing assumption
about the host (see "Unsure" below).

## Resources (feat-safe)

| Item | Used | Limit |
|---|---|---|
| Places | 26 | 32 |
| Rows | 35 | 40 |
| Delayed rows | 5 (ticker x2, end-drive, gap, pin-settle wait) | 24 |
| Counters | 2 (`c` preamble pairs, reload 31; `k` Sync-1 repeats, reload 2) | 8 |
| Channels | 1 (ch 0, `lsb`, host bytes) | 4 |
| Pins | CC = pin 8 (uo_out[0]); pins 0-4 are loopback registers Q0..Q3 and XP | |

Four fixup rows sit at fixed slots (@36-@39). The default row `FX -> P0` must rank below the three
exclusive special cases, and with 30 undelayed rows the automatic placement would spill rows into
the timed slots (manual 8.6).

## How the net works

- **Ticker.** `T0 DONE -> T1 after A` toggles CC at each cell start. `T1 -> T0 MID after H1-1` marks
  mid-cell, and exactly one immediate emission row consumes `MID` (toggling CC for a 1) and gives
  `DONE` back. Every cell is U = 167 clocks = 3.34 us (299.4 kbit/s), with the mid toggle 83 clocks in.
  Every bit, the preamble included, goes through the same two timed rows, so all cells are exactly
  the same length.
- **4b5b.** The code sent (b0 first) is `d0, X, d1', d2', d3'`. For n = 4..D it is just the nibble
  with X = 1 inserted after d0. For E and F, X = 0. For 0..3, d1'..d3' are fixed (111, 010, 101, 101)
  and X = 1, 0, 0, 0.
  - Rows L0-L2 copy d0..d2 to loopback pins Q0..Q2 and leave d3 at the channel's end bit.
  - After a 3-clock wait for the pins to read back (manual 4, rule 7), the fixup rows set X on pin XP
    and d1'..d3' on Q1..Q3, shifting d3 out. One row can test two pins plus the data bit.
  - Ten emission rows (two per code position) then send the five pins.
- **K-codes** use the same five pins and emission rows, with constant values written by spare pin
  actions of the preamble and dispatch rows. Sync-1 = Q 0,0,1,1 and X 0; Sync-2 = 1,0,0,1; EOP = 1,1,1,0.
- **Frame end.** After the EOP the ticker's next cell-start toggle is the trailing edge. `NEND`
  then blocks the ticker, and `T1 NEND EP -> TL after U-1 do CC low` drives CC low exactly 1 UI later.
  That changes nothing if the line is already low. `TL -> IDLE after G-1` (G = 1500) then holds the
  gap. The next frame's first edge comes at least about 1,680 clocks (33.6 us) after the trailing edge.

## pncheck (check_text, PRESETS["feat-safe"])

```
states 352, dead markings 0, pin waits 39
PASS       1-safety (no OVERFLOW)
PASS       pin-driver exclusion (no PINCLASH)
PASS       counter-action exclusion
PASS       channel-action exclusion
PASS       deadlock freedom
PASS       home-state reachability: home {IDLE} reachable from every state
```

## How I checked the waveform

- I wrote `.tmp/decode.py`, an independent decoder written from TASK.md. It finds the CC edges in the
  `run_handin.py --trace` output, splits frames, and BMC-decodes using half-cell and full-cell
  intervals. It then checks:
  - the 64 alternating preamble bits and the SOP;
  - every 5-bit symbol against TASK.md's table, and the EOP;
  - the header and data objects against MSGS.json, and the CRC against a CRC-32 of the decoded bytes;
  - every bit cell against 3.03-3.70 us, the preamble rate against the rest (0.25 %), the gap
    (>= 25 us), the end drive (<= 23 us), the line low at the start, and the frame count.
- I tested 4 sets of 14 messages: one hand-made set (0x2161 example, headers 0x0000 and 0x0041, a
  7-object message holding all 16 nibble values, 0x00000000 and 0xFFFFFFFF) and 3 random sets. All
  decode correctly with no timing errors.
- Measured on the trace (`.tmp/gaps.py`): every CC interval is 83, 84 or 167 clocks inside frames.
  The idle gaps are >= 2138 clocks, counted from the last edge. The last pin change is the last
  frame's end, with nothing after it.
- Host rule: OK on every run. Each send() used exactly its limit, and finish() used 0.
- The `--core plain` (model.py) trace is byte-identical to the fast core's.

## Hard, missing or unclear in the manual

- **3.6 / 8.6.** The priority rule with more than 16 undelayed rows is easy to get wrong. I pinned
  the four rows whose order matters with `@`.
- **4 (rule 7) / 5.2.** You need loopback pins as data registers to get 2-bit tests in one row. The
  3-edge readback delay is stated, but the manual does not suggest using pins 0-7 as storage.
- **13 says "no checksums".** It was not clear whether a host-computed CRC counts as "protocol work
  on the host" or as the "pass with host help" grade. I chose to claim host help.
- **7.2.** `CH empty` cannot mark a message end (the manual says so). With no spare host word, I
  relied on host pacing (waiting for `IDLE` in MARK) rather than decoding the header's NDO field in
  the net, which would cost too many rows.
- **9.3.** pncheck's FAIL for a timing-dependent design (an earlier idea gated the fixup on the
  ticker's `T1` with a read arc) would have been a false deadlock alarm. I spent one delayed row
  (`FW -> FX after 2`) to keep every check PASS.

## Decided while unsure

- **CC low 1 UI after a rising trailing edge**, as in the spec figure TASK.md mentions. That is far
  inside tEndDriveBMC (23 us). If the trailing edge leaves the line low, the `CC low` action makes no edge.
- **UI = 167 clocks** (3.34 us) rather than 166. Both are in range.
- **Loopback pins 0-4 move during frames.** Only pin 8 carries the protocol, and TASK.md says
  nothing about the other pins.
- **The end of a frame depends on host timing.** It relies on the host keeping the FIFO non-empty
  inside a message, which holds with `bench.send` (refill ~400 clocks against ~1,670 needed). A much
  slower host would cut a frame short.
