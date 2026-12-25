# MCS-48 external program fetch on PetriChip (feat-safe)

## Claimed grade: **pass**

The host only splits each message into bytes and pushes them: 3 host words per
message (limit 7), 0 in finish(). Every pin edge and all timing comes from the net.

## Host (handin.py)

- setup(): `bench.reset(start_high=True)`, then the first host access writes
  `PIN_OUT` = /PSEN high only (ALE low, A8-A11 low), then `load(mcs48.pn)`.
- send(): waits (free reads) until D1's TX FIFO is empty, then pushes
  `D0 <- addr & 0xFF`, `D0 <- data`, `D1 <- addr >> 8`. The D1 byte is the
  trigger: when the net loads it, both D0 bytes are already queued, so a
  machine cycle never waits for the host in the middle.
- finish(): waits (reads only) until both TX FIFOs are empty and the marking is
  back to `IDLE`.

## Net (mcs48.pn)

- Places: 25 of 32. Rows: 24 of 40. Delayed rows: 5 (ALE low, address hold,
  /PSEN low, /PSEN high, recovery). Counters: 0. Channels: 2 (D0 = BUS byte,
  lsb; D1 = A8-A11 in the low nibble, lsb).
- 19 undelayed rows, so 3 spill into timed slots (manual 8.6). No row depends
  on priority: the only place with two exit rows is B8, and they need the
  disjoint places H4 (address phase) and PD (data phase).
- One BUS shift chain (8 rows `Bi -> Bi+1 do ADi data CB, shift CB`), used
  twice per cycle: first for the address low byte, then for the data byte.
  A8-A11 go out on a parallel 4-row chain. 4 rows release the BUS after tLA.

Timeline (clocks of 20 ns, from ALE rise): address fully on BUS 1 clock before
ALE rises; ALE high 12 (240 ns); BUS held 5 after ALE fall (100 ns), then
released over 4 clocks (reads 0xFF on the pull-ups); /PSEN falls 10 after ALE
fall (200 ns); data shifted onto BUS over 8 clocks (complete 160 ns after /PSEN
falls); /PSEN low 25 (500 ns); data stays on BUS after /PSEN rises until the
next cycle; next ALE rise ≥ 29 clocks after /PSEN rise (580 ns), so tCY ≥ 76
clocks = 1.52 µs. In the runner, messages come about 16 µs apart because the
host is the slow part.

## pncheck (check_text, PRESETS["feat-safe"])

68 states, 0 dead markings, 3 pin waits (waiting in IDLE for a byte). PASS
1-safety, pin-driver exclusion, counter-action exclusion, channel-action
exclusion, deadlock freedom, home {IDLE}.

## How I checked the waveform

`check_trace.py` (in this folder) is a decoder I wrote from TASK.md. It reads a
`run_handin.py --trace` file, finds every /PSEN pulse and its ALE pulse, decodes
the address (BUS and A8-A11 at ALE fall) and the data (BUS at the first sample
with /PSEN high), and compares them with the expected messages. It measures
tLL, tLAFC2, tAL (BUS and A8-A11), tLA, tCC2, tCA2, tCY and the data stability
window, and checks that A8-A11 stay unchanged, that ALE stays low until /PSEN
rises, and that the BUS no longer shows the address at /PSEN fall.
- 65 messages (corner cases 0x000/0x00, 0xFFF/0xFF, 0x555/0xAA, 0xAAA/0x55,
  0x7A3/0x2C and 60 random) through `kit/run_handin.py`: all decoded right,
  all limits met, host rule OK, 3 words per send.
- A back-to-back test (.tmp/b2b.py, two messages queued with the engine
  stopped, so cycles run at the net's own speed): tCY 1.52 µs, tCA2 580 ns,
  all OK. This proves the net meets tCY on its own and does not rely on the
  host being slow.
- The plain Python core (`--core plain`) and the default C core give the same
  trace byte for byte (5 messages).

Measured: tLL 240, tLAFC2 200, tCC2 500, tAL(BUS) 260, tAL(A8-11) ≥ 360,
tLA ≥ 100, data valid ≤ 160 ns after /PSEN fall, all in ns.

## Hard, missing or unclear; decisions

- **Start-up pin levels (5.3).** /PSEN must idle high, but pins 8-14 can only
  start all low or all high. I chose all high, then `PIN_OUT` as the first
  host access (~195 clocks after reset). So the trace starts with ALE high for
  195 clocks and an ALE fall with no /PSEN pulse (with BUS floating at 0xFF
  and A8-A11 high). I count that as an allowed non-fetch ALE (its rise is
  not in the trace; tLL is met and the next ALE is ~50,000 clocks later).
  Starting low instead would give a lone /PSEN rising edge, which "no other
  /PSEN pulses" forbids. This is the one point where I am unsure how the judge
  sees it.
- **"BUS stops carrying the address" (TASK step 3).** I release all eight BUS
  pins (pull-ups, so they read 0xFF) between tLA and /PSEN fall, as a real
  8039 does, and drive the data only after /PSEN falls. If the address low byte
  is 0xFF, the released BUS looks the same as the address. That cannot be told
  apart on the wire.
- After /PSEN rises the data stays on the BUS until the next cycle ("between
  messages: BUS ... at any value"). A real memory would stop driving it.
- **Manual 3.5/8.3:** a row has one channel and one end bit, so eight parallel
  BUS pins have to be set one per clock (8 clocks per byte). The manual does
  not say this directly. I worked it out from the row format. Sharing one chain
  between the two phases, with the phase picked at the exit by H4/PD, keeps
  the net within 32 places.
- **Manual 5.3:** it is not clear whether a `PIN_OUT` write before `load()` is
  kept. It is: load writes `PIN_OUT` again from the `pin` lines, and both
  writes give the same idle levels.
- Shell heredocs are blocked in this sandbox, so test scripts are files in .tmp/.
