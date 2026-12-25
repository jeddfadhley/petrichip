# SLE 4442 reader on PetriChip (feat-safe): notes

## Claimed grade: pass

The net produces all the signalling on its own: reset and ATR (once, after load), the start
condition, 24 bits LSB first, the stop condition, then 8n+1 read pulses (n = 256-addr for 0x30,
n = 4 for 0x31/0x34) or processing pulses until the card releases I/O (0x33/0x38/0x39/0x3C).
It decodes the control byte itself. The host only passes fields:

| send() writes | words |
|---|---|
| COUNTER 2 reload register = `addr` | 1 |
| D0_FIFO = `cmd`, `addr`, `data` (bits on the wire) | 3 |
| D1_FIFO = `cmd` (a copy the net decodes) | 1 |

5 words per message (limit 7); finish() writes nothing. The only extra host logic is timing:
before writing the reload register, send() waits (free reads) until D1's TX FIFO is empty,
i.e. until the net has started the previous command and copied the old `addr` into the counter.
finish() polls MARK until the net is idle with both FIFOs empty.

## Resources

- Places: 26 of 32. Rows: 38 of 40. Delayed rows: 11 (all in the pulse engine). Rows in
  timed slots: 24 (13 undelayed rows spill over; nothing relies on priority).
- Counters: 4. `cbit` (8, bits per byte sent), `cr4` (32: reset + 32 ATR pulses = 33, and the
  33 pulses of 0x31/0x34), `crd` (reload written by the host with `addr`, counted up with `inc`
  once per byte until it wraps to 0: 256-addr bytes), `crb` (7, bits per byte read).
- Channels: 2. D0 (lsb, sends cmd/addr/data with `od` on pin 0), D1 (lsb, control-byte decoder).
- Pins: RST = 8, CLK = 9 (push-pull, low), I/O = 0 (`od` / `low` / `release` only, never high).

## Design

One pulse engine: `GO` -> 5 us -> X point (CLK low) -> 5 us -> CLK rise -> 5 us -> Y point
(CLK high) -> 5 us -> CLK fall -> `DONE`. The X rows are delayed rows out of `GO`, one per mode
(RST high for the reset pulse, data bit, stop's I/O low, processing check, "nothing" for the
rest); the Y rows put the start fall and the stop release mid-high. Mode places plus counters
decide what follows each `DONE`. CLK high = 500 clocks (10.00 us), low = 501 (10.02 us),
period 1001 clocks (20.02 us, 49.95 kHz). Every I/O or RST change by the reader is 5 us from
the neighbouring CLK edges.

Processing: the X row of `M_PROC` needs I/O low for 5 us (then pulses on) or high for 5 us
(then ends, CLK low). The card pulls low 2 us after the stop's falling edge and releases 2 us
after a falling edge, so the decision is always taken with the card's level settled; nothing
is counted. Reads end with full 8n+1 pulses (no break is used).

Decoder: PROC if bit1 or bit3 of the control byte; otherwise 0x31/0x34 if bit0 or bit2
(flag place `NZ`), else 0x30. Only the seven listed commands are expected; other values
still complete safely but get one of these three treatments.

## pncheck (check_text, feat-safe)

states 12109, dead markings 0, pin waits 39. PASS: 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, deadlock freedom, home state {M_IDLE}.

## How I checked the waveform

- `.tmp/test.py`: runs handin.py through kit/blindkit.run (the judge's glue and host-word rule)
  on the bench with my own SLE 4442 card model on pin 0 (ATR A2 13 10 91, I/O changes 2 us after
  a CLK fall, processing 255/124/2 pulses, reads 8n bits then release). The card decodes each
  command from the wire; all commands matched the messages. A checker on the recorded pins
  tests CLK high/low >= 9 us, period >= 20 us, setup/hold >= 1 us for every I/O and RST change
  in CLK low, start/stop edges >= 1 us inside CLK high, no RST change in CLK high.
- `.tmp/pulses.py`: splits the trace into CLK pulses without the card model: one pulse with
  RST high, then 32 before the first start; per command: start pulse, 24 data pulses, stop
  pulse, then exactly 8n+1 (reads) or 255/124/2 (processing) pulses.
- Seeds with 6-40 random messages, including 0x30 at addr 0 (2049 pulses), 254, 255; fast core
  and plain model.py core agree. kit/run_handin.py: 5 host writes per send, host rule OK.

## Hard / unclear in the manual, and decisions

- 40 rows is the real limit here: a first design with a full decode tree needed ~49 rows.
  Folding the X/Y handlers into the delayed engine rows, doing the reset pulse + ATR with the
  same 33-pulse loop as 0x31/0x34, and decoding with a flag place got it to 38.
- Manual section 6 / 9.5: it is not said in so many words that a host write to a reload
  register during send() is safe while the net runs; I synchronise on D1 empty so the reload
  register is only rewritten after the net has used it.
- TASK.md does not say whether the stop pulse's rising edge counts as a bit; I give exactly
  24 data pulses, then the stop pulse (I/O low at its rise, released mid-high), as TASK.md
  describes. My own card model had to be told to ignore the stop pulse's rise.
- pncheck section 9.3: the counter whose reload the host writes is checked only with its
  file reload value (0); safety does not depend on its value.
- Run time: a 0x30 read at addr 0 takes about 2.05 M clocks; many such messages could
  approach the 100 M clock cut, which I cannot control (CLK is already near 50 kHz).
