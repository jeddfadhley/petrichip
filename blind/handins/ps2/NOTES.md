# PS/2 device-to-host transmitter: notes

## Claimed grade: **pass**

The net generates everything on the wire: the start bit, 8 data bits LSB first,
**odd parity (computed in the net)**, the stop bit, every Clock pulse and all the
timing. The host only pushes the message's bytes as given, one host word per byte,
into channel 0's TX FIFO. When the FIFO is full it waits, using free STATUS reads.
`finish()` writes nothing. It polls TX-empty and the `IDLE` place (both reads)
until the last frame and its idle gap are over.

## Files
- `ps2.pn`: the net.
- `handin.py`: setup / send / finish.
- `check_ps2.py`: my own decoder and timing checker, written from TASK.md
  (`python3 check_ps2.py TRACE MSGS.json`).

## Resources (feat-safe)
- Places: 13 of 32 (IDLE S1 LO HIA HIB PE PO PHB PLO SHA SHB SLO GAP).
- Rows: 15 of 40. 14 are delayed and sit in timed slots 0-13. The one immediate
  row, `IDLE -> S1`, sits in slot 24.
- Counters: 1 (counter 0, reload 8, counts the data bits).
- Channels: 1 (D0, lsb). Its `in` pin is DAT, but `shift` input is never used.
- Pins: 0 = Clock (uio[0]), 1 = Data (uio[1]). Both are declared `z` and are
  only ever pulled `low` or `release`d, so they are open-collector.

## Timing (50 MHz, 1 us = 50 clocks)
- Clock low 35 us (1750 clocks) and Clock high 35 us inside a frame, so the period
  is 70 us (14.3 kHz).
- Data changes 17.5 us after a rising Clock edge (T2 = 17.5 us). That is 17.5 us
  before the next falling edge (T1 = 17.5 us).
- Start bit: Data falls while Clock is high, and the first falling Clock edge comes
  17.5 us later.
- After the 11th rising edge the net waits 55 us (`GAP`) before the next start
  edge can happen. The start row also needs both lines read high.
- Each frame takes about 40,600 clocks. In my run, 193 bytes took 7.8 M clocks, so
  the 25 M limit allows about 600 bytes.
- Parity uses places PE and PO, which count the ones seen so far. The `bit1` data
  rows toggle between them. At the parity bit, PE releases Data (1) and PO pulls it
  low (0). Both parity rows end in PE, ready for the next frame.

## pncheck (`check_text(text, PRESETS["feat-safe"])`)
58 states, 0 dead markings, 16 pin waits. PASS on all of these: 1-safety,
pin-driver exclusion, counter-action exclusion, channel-action exclusion,
deadlock freedom, and home state {IDLE PE}.

## How I checked the waveform
- I ran `kit/run_handin.py ps2 MSGS.json --trace` (the host-word rule reported
  OK) on these message sets:
  - 44 messages (193 bytes): random lengths 1-8 and values, plus
    `[0xE0,0xF0,0x7C]`, `[0]`, `[255]`, and an 8-byte message.
  - 8 x 0x00, 8 x 0xFF, 8 x 0x80, and mixed patterns, on the `plain` Python core
    as well as the C core.
- My checker (`check_ps2.py`) decoded every frame and found all bytes equal to
  the messages, with no errors. It checks:
  - Clock low and Clock high are 30-50 us, and the period is 60-100 us.
  - T1 is 5-25 us, including for the start bit. T2 is at least 5 us.
  - Data changes at most once per high phase, never while Clock is low, and never
    on a Clock edge.
  - Clock was high at least 50 us before each start bit, counted from the last
    rise or from clock 0.
  - Start bit 0, odd parity, stop bit 1, Data high after the stop bit.
  - No pulses outside frames, and the bus is idle at the end.
- I made a deliberately broken copy of the net in `.tmp/` (short high phase,
  wrong parity). The checker flagged both faults.
- The raw edge spacing in the trace is 875 / 1750 / 2750 clocks, as designed.

## Hard, missing or unclear in the manual; decisions
- §3.5 / §5.1: the manual does not show an open-drain *control* line, only `od`
  for data. I used `low` / `release` for Clock, and `low` / `release` for Data
  chosen by `bit0` / `bit1` rows, instead of `od`. This lets the same row update
  parity.
- §7.1: a `chan` needs an `in` pin even for a transmit-only channel, and the
  default is pin 0 (my Clock). I named DAT to be explicit. It is harmless because
  the net never shifts in a value that it uses.
- §5.3 vs. the bench docstring: pins 0-7 float (pulled up) from reset, so the
  bus is idle high from clock 0 and I did not need `start_high`. The manual's
  start-up section is mostly about pins 8-14, which this task does not use.
- §3.2: an immediate row (slot 24) behind the delayed `GAP` row adds 1 clock. I
  wrote `after TGAP-2`, following §10.2.
- I decided to wait for FIFO room in `send()` with `bench.run(500)` between STATUS
  reads. Reads are free, and the wait advances only the chip clock.
- I chose a mid-range rate (35/35 us) instead of the fastest allowed, to keep a
  margin on every limit. I did not model inhibit or host-to-device: TASK.md says
  the host never inhibits.
