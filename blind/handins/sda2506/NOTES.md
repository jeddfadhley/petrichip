# SDA 2506-5 erase/write controller on PetriChip (feat-safe)

## Claimed grade: pass

The host only passes the message's fields. For each message it pushes these bytes into
channel 0's TX FIFO: the op (0 = write, 1 = erase), then for a write the data byte, then
the address. That is 3 host words for a write (limit 6) and 2 for an erase (limit 5).
finish() makes no writes: it reads TX-empty and MARK until the net is back in IDLE,
which means the last CE pulse has ended. The net does everything else: the bit order,
the constant control bit 1, the mode-select level, the CE pulse and all timing.

## Resources (`sda2506.pn`)

- Places: 18 of 32 (INIT IDLE OP WM EM DLD DSET DLO DHI ALD ASET ALO AHI CLO CHI MS PROG POST)
- Rows: 21 of 40. 14 are delayed (timed slots 0-13) and 7 are immediate (slots 24-30).
- Counters: 3. c8 (reload 8) counts the data bits, c7 (reload 7) the address bits, and
  cp (reload 10) the 1 ms programming ticks.
- Channels: 1 (D0, lsb, input pin 15, which is unused).
- Pins: CLK = 8, DATA = 9 and CE = 10. They are declared low, low and high, so CE goes
  high when the net loads.

## Timing (T = 300 clocks = 6 us, P = 50,000 clocks = 1 ms)

- DATA changes on the same edge as the CLK fall, and CLK rises T clocks later. So CLK
  high = 6 us, CLK low >= 6 us, DATA setup >= 6 us and DATA hold >= 6 us. The bit rate
  is about 83 kHz, below the device's maximum of about 125 kHz.
- After the control bit, the CLK fall also sets DATA to the mode select (low = write,
  high = erase). CE falls T clocks later.
- CE stays low for (10+1) x 50,000 = 550,000 clocks = 11 ms, above the 10 ms limit.
  DATA and CLK do not change during that time.
- After CE rises there are >= T clocks (plus hops) before the next first CLK rise. At
  start, CE rises when the load writes PIN_OUT, and the INIT wait gives another T before
  any clock.
- Each message takes about 0.56 M clocks (11.2 ms). 16 messages come to about 9.0 M
  clocks, against the 20 M limit.

## pncheck (check_text, feat-safe)

70 states, 0 dead markings, 5 pin waits. PASS on 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, deadlock freedom, and home {IDLE}.

## How I checked the waveform

`.tmp/check.py` is a decoder I wrote from TASK.md. It reads the `--trace` file from
`kit/run_handin.py` and does three things:

- It collects the DATA level at each CLK rise while CE is high, and splits commands at
  each CE pulse.
- It compares each command's bits and mode-select level with the expected ones: D0..D7,
  A0..A6, 1 with mode 0 for a write, and A0..A6, 1 with mode 1 for an erase.
- It checks every limit in TASK.md: CLK high and low >= 4 us, DATA setup and hold >= 1 us,
  CLK fall to CE fall >= 4 us, no CE fall with CLK high, mode setup >= 1 us, DATA
  unchanged and no CLK edges while CE is low, CE low >= 10 ms, CE rise to CLK rise >= 4 us,
  no trace ending with CE low, and no CLK before CE has been high.

Results:

- Six message sets of 12 to 16 messages passed with 0 errors. They included addresses 0
  and 127, and data 0 and 255. The host rule was OK every time, and the longest run took
  8.99 M clocks.
- I fed the decoder the wrong message list on purpose, and it reported the mismatch.
- One run with `--core plain` (the Python model) gave a trace byte-identical to the
  C core.

## Hard, unclear or decided

- TASK.md "Host": I decided that coding the op as a byte 0/1 counts as "the message's
  fields as given". The net generates the control bit 1 itself. The host sends the
  address as is (0..127), so the host does not compute A|0x80.
- I could not tell whether the mode-select DATA may change at the moment of the last CLK
  fall. TASK.md only requires DATA hold >= 1 us after the rise and setup >= 1 us before CE
  falls. I change DATA at the fall, 6 us after the last rise.
- Manual section 13: a delay is at most 65,536 clocks, so the 10 ms wait needs the
  counter loop around a delayed row. Section 6 and the pattern in section 11 were enough
  to build it.
- Pins start low and CE goes high only when load() writes PIN_OUT, at about clock
  49,000 (section 5.3). TASK.md allows this ("lines are low at power-up"), so I did not
  use start_high. That option would also have raised CLK and DATA.
- The judge's RTL rerun: the net does not depend on anything that differs between the
  model and the RTL in section 9.7. There are no row reads and no rows written while the
  engine runs.
