# ir_sirc: Sony SIRC transmitter on PetriChip (feat-safe)

## Claimed grade: **pass**

The net makes every edge on pin 8: the start burst, every bit mark and
space, the field order and widths, and the 45 ms frame period. The host only
pushes the message's fields, as they are given, as bytes into D0's TX FIFO:
`bits` (12/15/20), `command`, `address` and, for 20-bit frames, `extended`.
That is 3 host words for 12- and 15-bit messages (limit 6) and 4 for 20-bit
ones (limit 7). finish() writes nothing. The host does no bit or field work:
the net reads the `bits` byte itself to pick the address width and whether an
extended field follows.

## Files
- `sirc.pn`: the net.
- `handin.py`: setup / send / finish.
- `check_sirc.py`: my decoder and limit checker, written from TASK.md (not used by handin.py).
- `mkmsgs.py`: writes test message files (scratch tool).

## Resources (feat-safe: 32 places, 40 rows, 24 timed)
- Places: 20 (IDLE GAPOK H0-H3 ST S1 S2 SSP MARK0 SP F_CMD F_A5 F_A8 F_EXT M12 M15 M20 TMR)
- Rows: 25, of which 13 are delayed (timed slots 0-12) and 12 are immediate (slots 24-35)
- Counters: 4 (cC reload 6, cA reload 4, cB reload 7, g reload 45)
- Channels: 1 (D0, lsb). Pins: pin 8 only, declared `high`.

## How the net works
- `IDLE GAPOK -> H0` loads the header byte (`bits`). Its bit 0 is 1 only for 15.
  Otherwise three shifts bring bit 3 to the end (1 for 12, 0 for 20). This marks
  one mode place: M12, M15 or M20.
- `ST -> S1 TMR` pulls the line low and starts the 45 ms timer. Two `after 2T-1`
  rows give the 4T mark, since 120,000 clocks does not fit in one DELAY.
  Then comes a T space. The row that ends the space loads the command byte and
  starts the first mark.
- `MARK0`: two delayed rows guarded `D0 bit0` / `D0 bit1` end the mark after
  T or 2T, raise the line and shift.
- `SP`: for each field there is a "next bit" row (`c != 0`, `after T-1`, line low,
  dec), a "next field" row (`c == 0`, `after T-1`, load the next byte, line low,
  reload) or an immediate end row back to IDLE. A field flag place (F_CMD, F_A5,
  F_A8, F_EXT) is held as a token and the mode place is read by test arc. Each
  counter is reloaded with width-1, so a field sends exactly 7, 5 or 8 bits.
- Timer: `TMR -> TMR when g != 0 after 49999 do dec g` runs 45 times, then
  `TMR -> GAPOK`. The next start burst cannot begin until 45 ms + about 3 clocks
  after the previous one began.
- With T = 30,000 clocks every timed run is exact: 120,000 / 30,000 / 60,000 clocks.
- Host: `reset(start_high=True)`, so pin 8 is high from clock 0 and stays high
  through the load. send() waits (free reads) until D0's TX FIFO is empty, so
  the previous message's bytes have all been taken, then pushes 3 or 4 bytes.
  The 4-deep FIFO is never overrun. The first data byte is needed 3 ms after the
  header is taken, and the host's pushes finish in about 1,000 clocks.
  finish() waits until the FIFO is empty and IDLE is marked again: the last
  frame's last mark has ended.

## pncheck (check_text(text, PRESETS["feat-safe"]))
states 4895, dead markings 0, pin waits 57. PASS on all six checks: 1-safety,
pin-driver exclusion, counter-action exclusion, channel-action exclusion,
deadlock freedom, and home {IDLE GAPOK} reachable from every state.

## How I checked the waveform
`check_sirc.py` decodes the `run_handin.py --trace` file from pin 8 by itself.
It checks:
- the start mark is 2.4 ms ±10%;
- every space and bit mark is within ±10%;
- the bits are command, then address (5/8), then extended, each LSB first, and
  they equal the messages;
- frames are at least 40.5 ms apart, start to start;
- no initial low run lasts more than 1 ms;
- the line is high at the end.

Runs, all OK, host rule OK:
- 11 messages with all three lengths and the extreme values (0/127, 0/31/255,
  0/255, the 0x15/0x1A/0x05 example, 0x55/0xAA). The only run lengths seen are
  30,000, 60,000 and 120,000 clocks plus idle gaps. Frames are 45.000 ms apart.
  The run takes 23.6 M clocks.
- 11 × the longest frame (20 bits, all ones): 24.5 M clocks, well inside 52 M.
- 3 random sets.
- 3 messages run on `--core plain` (model.py) give a trace byte-identical to the
  fast core.

## Hard, missing or unclear in the manual, and decisions
- §13 says a delay is at most 65,536 clocks, but `after` takes at most 65,535
  (§8.4). Either way 4T = 120,000 needs two rows. I chained two 2T rows rather
  than a counter.
- §5.3 / TASK.md: a load takes about 50,000 clocks, which is right at the 1 ms
  limit for the initial low run. I decided to use `reset(start_high=True)`, so
  pin 8 is never low before the first frame. Pins 9-14 also start high and drop
  at load; TASK.md says nothing else is used, so I assumed this is harmless.
- The host-word rule says fields go "as given". I pass `bits` itself as a byte
  and decode it in the net. I did not have the host pick an address width or a
  counter value, because that might count as host protocol work.
- The 45 ms period: I chose to enforce it in the net, start to start (exactly
  45 ms plus about 3 clocks), rather than leave a fixed gap after each frame.
- "After the last bit's mark the line stays high": no trailing space is timed.
  The line simply stays high and the net returns to IDLE.
- §3.5 had the key fact for loading: the load in the row that starts the mark
  is seen by the `bit0`/`bit1` guards from the next edge.
