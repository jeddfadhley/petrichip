# AVR PDI programmer on PetriChip (feat-safe)

## Grade claimed

**Pass with host help.** The host does one piece of protocol work: it **packs the
instruction byte** from the message fields (opcode from a table of the 8 ops, then
`asize-1`/`dsize-1`, `ptr` or `reg` in the low bits). This is like the manual's I2C
example (10.5), where the host packs `addr<<1|rw`, but it does involve a table and a
`-1`, so I claim host help rather than a plain pass. Everything else the host sends
is fields as given, split into little-endian bytes: addr, value, values, count (as
`dsize` bytes for REPEAT) and key. For loads it also writes three counter reload
registers with fields: items (`1` for LDS/LDCS), dsize (`1` for LDCS) and asize
(`0` for LD/LDCS).

The net does the rest: PDI_CLK (1 MHz, 25/25 clocks), the enable sequence (21+ idle
bits), start bit, LSB-first data, **the even parity bit (the net computes it with
the places PE/PO)**, two stop bits, back-to-back frames, releasing PDI_DATA after the
last stop bit of LDS/LD/LDCS, waiting through the guard time, clocking the whole reply
(items × dsize frames, nested counters) and taking the line back in the bit after the
reply's last stop bit.

## Resources (net `pdi.pn`)

- Places: 19 of 32
- Rows: 31 of 40. Delayed: 2 (the PDI_CLK half periods). The other 29 have no delay,
  so 13 of them spill into timed slots. No two of them can be enabled together, so
  priority does not matter (pncheck ignores priority, and its safety results hold).
- Counters: 7 of 8 (n bit count, i items/read flag, d dsize, a asize, s reply-bit
  skipper, e enable bits, t reply timeout)
- Channels: 1 (D0, lsb, input on pin 0)
- Pins: 8 = PDI_CLK (uo_out[0], push-pull), 0 = PDI_DATA (uio[0]: driven high/low
  while sending, `release` while the target sends)

## pncheck (`check_text(text, PRESETS["feat-safe"])`)

states 166, dead markings 0, pin waits 16. PASS on all of: 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock freedom and
home-state reachability (`home {CH IDLE PE}`).

## How it works

- `CL -> CH after 24` / `CH -> CL TICK after 24 when not TICK`: a free-running clock.
  TICK means "a falling edge just happened". Every data-side state consumes each TICK
  (by an idle row if it has nothing to do), so the data changes 1 clock after each
  falling edge and 24 clocks before the rise. The `not TICK` makes 1-safety provable.
- The host waits (reads only) for the net to be idle (place IDLE marked and D0 TX
  empty) before it changes any reload register. A frame that starts from IDLE does
  `reload i`: i = 0 means a write, and after the frame the net goes back to IDLE.
  i != 0 means a read: the net sends `a` operand bytes (`load` waits for each), then
  releases the line.
- The reply: the net samples PDI_DATA at each TICK. That is the level 1–2 clocks
  before the falling edge, the end of the bit just finished (the target sampled on the
  rise and changes only after the fall). The first low bit is a reply start bit. The
  net then skips the other 11 bits and counts frames with d (inner) and i (outer).
  Because the net waits for the start bit rather than counting G, any CTRL guard
  setting works with no host help. The timeout `t` (250 bit-times, more than 128)
  returns to IDLE if no reply ever comes, so a silent target cannot hang the net.

## How I checked the waveform

1. `.tmp_test.py` (in this folder) runs the hand-in through `blindkit.run`, the same
   path as the judge, with my own PDI target model on the pins. The target samples on
   rises, checks parity and both stop bits on every frame, decodes instructions
   (REPEAT included), tracks the CTRL guard time (128…2) and replies after G idle
   bits, changing data after falls. It flags any clock where the chip drives the line
   while the target owns it. A checker on every clock tests limits 1–4:
   - 16 high cycles before the first start (I got 21–45)
   - periods ≤ 100 µs
   - phases ≥ 50 ns
   - no data change while CLK is high

   Six random 40-message runs passed, plus one directed run: LDS asize 4/dsize 4;
   STCS CTRL 7, 6, 5, 3, 0 (G = 2, 2, 4, 16, 128) each followed by loads; REPEAT 63 +
   LD 64×4 (256 reply frames); REPEAT 63 + ST 64×4; KEY; STS. In every run the bytes
   the target received equal the encoded stream, there were no frame errors and no
   contention, and every reply was clocked to its last stop bit.
2. `kit/run_handin.py` (fast and plain cores, same result) gave host rule OK. The worst
   case is LDS asize 4: 8 of 9 words. `.tmp_decode.py` decodes the `--trace` file
   independently: period exactly 50 clocks, phases 25, no data change while CLK is
   high, 21 idle bits before the first start, and every frame exactly as expected
   with correct parity.

## Hard, missing or unclear in the manual / decisions

- §5.3 / bench: I used `reset(start_high=True)` so PDI_CLK (pin 8) idles high until
  the net runs. With start low, the first PDI_CLK edge would be a rise; either should
  satisfy "from the first falling edge". The other uo_out pins are unused.
- §8.6: with more than 16 undelayed rows, the extra rows spill into timed slots and
  priority shifts. I designed every pair of rows that share an IN place to be
  mutually exclusive by guards, so the slot order is irrelevant.
- §6 / §9.5: counters can only be loaded from reload registers, not from FIFO bytes.
  So message lengths for loads have to come in through COUNTER writes, and the host
  must wait until the net has used the old values. The manual does not discuss this
  synchronisation pattern; I used free reads of MARK and D0_CFG.
- §4 rule 4 + §3.5: I took "pin guard at edge k sees pad at k-2" to place the reply
  sampling just before the falling edge. This is verified on the model.
- Protocol decisions, unsure (no spec access):
  - the REPEAT count is sent as `dsize` bytes, LE (as real PDI does)
  - REPEAT affects only the instruction right after it
  - the target replies to LDCS on any reg
  - the line is driven high (push-pull) while idle and while sending. PDI_DATA has a
    pull-up, and push-pull matches the real PDI programmer.
- Not handled: if the target answers after more than 250 idle bits, the net gives up
  and later contention could follow. TASK.md says G ≤ 128.
