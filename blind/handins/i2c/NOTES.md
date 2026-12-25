# I2C controller (write transfers), PetriChip feat-safe

## Grade claimed: pass

The net does all the signalling: START, the 7 address bits and R/W = 0, the
data bytes (MSB first), the released SDA in each 9th (ACK) clock, and STOP. The host
only pushes the message's fields into D0's TX FIFO: `addr` **as given (not
shifted)**, then each data byte as given. That is 1 + len(data) host words per
message (limit len(data) + 5). finish() writes nothing. The host computes
nothing. The net shifts the address left by one itself (see "Decisions").

One limit holds for every possible hand-in, not only this one: 14 messages
of 64 bytes are 14 x 65 x 9 = 8,190 SCL periods. At 100 kHz that is 81.9 ms,
which is more than the 80 ms run limit, so no Standard-mode controller can
send it. My hand-in uses 502-clock periods and about 4,520 clocks per byte,
plus about 50,000 for setup, about 1,000 per message and the 20,000-clock
tail. So it fits about 865 bytes in total (13 messages of 64 bytes took 3.91 M
clocks, which is fine). Above that, the run passes 4 M clocks. A random draw
of up to 14 messages with lengths 0-64 comes near this only if almost every
message is full length.

## Resources

- Places: 12 of 32 (IDLE S1 S2 LO SET RISE ASET ARISE ACKED P1 P2 P3)
- Rows: 14 of 40. 12 delayed (timed slots 0-11) and 2 immediate
  (`IDLE -> S1`, `ACKED -> LO`)
- Counters: 1 (counter 0, reload 8, counts bits)
- Channels: 1 (D0, msb first, `in SDA`)
- Pins: 0 = SCL and 1 = SDA, both `z` (open drain: only `low`, `release` and `od`
  are used, so neither line is ever driven high; my checker confirms this on every clock)

## pncheck (check_text, PRESETS["feat-safe"])

states 34, dead markings 0, pin waits 12. Every check is PASS: 1-safety,
pin-driver exclusion, counter-action exclusion, channel-action exclusion,
deadlock freedom, and home-state reachability (home {IDLE}).

## How I checked the waveform

`.tmp/check.py` (scratch, outside the hand-in) runs handin.py through
`kit/blindkit.run`. That is the same path and host-word rule as
`kit/run_handin.py`. It adds a target model built from TASK.md: it ACKs 15
clocks (300 ns) after the fall that ends bit 8, releases 15 clocks after the
fall that ends bit 9, and never stretches. It records SCL and SDA on every clock,
and an independent decoder checks the following:
START/STOP detection, 9-bit groups, the decoded bytes against
`[addr<<1] + data`, ACK = 0, no SCL pulses outside START..STOP, no SDA change
while SCL is high or on an SCL edge clock, idle-high at the start and end, no
wire change after finish(), the 4 M clock limit, and every Table 10 limit. Measured
values were the same on every run (clocks of 20 ns):

| Limit | Needed | Measured |
|---|---|---|
| SCL period rise-rise / fall-fall | >= 500 | 502 min (99.6 kHz) |
| tLOW | >= 235 | 251 min |
| tHIGH | >= 200 | 251 min |
| tHD;STA | >= 200 | 215 |
| tSU;DAT | >= 13 | 126 min |
| tVD;DAT | <= 172 | 126 max (the target's ACK release lands at 15) |
| tSU;STO | >= 200 | 215 |
| tBUF | >= 235 | 245 min |

Runs: 10 random seeds of 14 messages (0-64 bytes), 14 address-only
messages (0x08/0x77), edge bytes (0x00, 0xFF, 64 x 0xFF, 64 x 0x00), and 13 x 64
bytes. All of them decoded exactly, with no errors and the host rule OK. The
plain `model.py` core gave the same result and clock count as the fast core.
`kit/run_handin.py ... --trace` also reports host rule OK. With no target on
that bench, the 9th clocks read as NACK, which the net ignores by design.

## Hard, missing or unclear in the manual, and decisions

- **Host shifting the address (TASK "Host" vs section 10.5).** The manual's
  I2C example has the host push `addr<<1`. TASK.md forbids "protocol work"
  on the host, so I did not use that. Instead, `S1 -> S2` does one
  `shift D0` while the net itself holds SDA low for START. The fill bit
  (section 3.5: `shift` fills bit 0 on an msb channel, from the `in` pin)
  is therefore 0, which gives R/W = 0. By rule 6 of section 4, the shift
  samples the pad from 2 edges earlier, and SDA has been low for Q clocks
  by then.
- **ACK is not checked.** TASK says that NACK need not be handled. Checking it
  would also hang or misbehave on the local runner, which has no target. The
  controller releases SDA for the 9th clock and goes on either way.
- **Message framing.** STOP is sent when the FIFO is empty after an ACK
  (section 7.2 warns that `empty` cannot tell the end of a message from a
  late host). So send() first waits (free MARK reads) until the token is in
  P1/P2/P3/IDLE, which means STOP is committed and the FIFO is no longer
  read. It then pushes the bytes with `bench.send`, which polls TX-full. The
  host refills within about 400 clocks, while each byte lasts about 4,500. finish()
  waits for IDLE and an empty FIFO.
- **Timing counts (sections 3.2 and 4).** A pin guard on our own released
  line becomes true 3 edges later (section 4, rule 7), and every immediate hop adds
  a clock. I did not count these by hand. I tuned the constants against the measured
  trace and then added 1 clock of margin to every SCL phase (period 502, not 500).
- Section 9.5 says the load takes about 50,000 clocks. In my runs it took 49,952.
- Section 5.3 and the task text both say pins 0-7 float (pulled up) after reset.
  The net declares SCL/SDA `z`, so loading causes no glitch.
- Unclear, so I decided: whether the judge counts the 20,000 tail clocks inside
  the 4 M limit. blindkit.py does (it checks `bench.cycles` after the
  tail), so I assumed it.
