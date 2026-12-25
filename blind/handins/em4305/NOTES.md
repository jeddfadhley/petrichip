# EM4305 downlink on PetriChip (feat-safe): notes

## Grade claimed: **pass**

The host only passes the message's fields. Each message is 5 host words, all
pushed into D0_FIFO (the limit is 9):
- byte 0: the command's 3-bit code from the datasheet (bit 0 = C0, bit 1 = C1,
  bit 2 = C2: login 0b100, write 0b010, protect 0b011), with the address in
  bits 3-6 for write (0 for login and protect);
- bytes 1-4: the word (password or data), least significant byte first.

The host computes nothing else. The net does all of the following:
- the leading 0;
- the command parity;
- deciding whether an address group follows (write: C2 = 0 and odd parity);
- the address group and its parity (A0-A3, then bit 7 of byte 0 and a fill bit, both 0);
- the four row parities;
- the 8 column parities;
- the stop bit;
- all carrier, First Field Stop, gap and minimum-field timing.

The host never writes counter reloads, pins or tokens after setup().
finish() only reads MARK and D0_CFG, until the last command's stop bit is
over (modulator back in IDLE, sequencer in SI, FIFO empty).

## Resources (feat-safe: 32 places, 40 rows, 24 timed, 8 counters, 4 channels)

| | used |
|---|---|
| places | 29 (modulator 14, sequencer 15) |
| rows | 39 of 40 |
| delayed rows | 6: carrier high and low halves, segment end, FFS, write gap, data-bit CP shift (`after 3`) |
| rows in timed slots | 23: the 6 delayed rows and 17 immediate rows that spill over (8.6). No correctness depends on slot order: rows that share an IN place have guards that cannot all be true together, and pncheck passes, and it ignores priority. |
| counters | 6: cyc (16 cycles/segment), segs (25: idle field), ng (4 data rows), c3 (3 cmd bits), c6 (6 address bits), n8 (8 data / column bits) |
| channels | 2: DD = 0 (host bytes, lsb, fills from pin ZERO), CP = 1 (column-parity register, lsb, fills from pin FB) |
| pins | 8 = antenna (uo_out[0]). Also uio[0] = FB (the column-parity feedback, driven by the net and read back by CP) and uio[1] = ZERO (driven low, DD's fill bit). These two toggle or sit low on uio and carry nothing of the protocol. |

How it works:
- **Modulator.** The carrier runs as H/L halves of 200 clocks each, in
  segments of 16 cycles. At each segment end (place SEG, one clock before the
  next rising edge is due), the mode decides what comes next:
  - idle: count 25 more segments, then wait for a command (the lead-0 token N0);
  - start of a command: the First Field Stop;
  - after the first half of a bit: carrier again for a 1, a write gap for a 0;
  - at a bit boundary: take the next bit token N1/N0/NEND and hand REQ to the
    sequencer.
- **Sequencer.** It answers each REQ with the next bit:
  - Row parity is the place POD.
  - Column parity uses channel CP as a rotating 8-bit register. For each data
    bit, FB is first set to CP's end bit, toggled if the data bit is 1, then
    shifted back into CP. After 8 bits every column has been updated in place.
  - The 8 column bits are sent by shifting CP out with FB low, so CP is zero
    again for the next command (reset makes it zero for the first one).

## pncheck (check_text(text, PRESETS["feat-safe"]))

```
states 59507, dead markings 0, pin waits 88
PASS       1-safety (no OVERFLOW)
PASS       pin-driver exclusion (no PINCLASH)
PASS       counter-action exclusion
PASS       channel-action exclusion
PASS       deadlock freedom
PASS       home-state reachability: home {H IDLE SI} reachable from every state
```

pncheck found two real problems in the first draft, both now fixed:
- **1-safety FAIL on NEND.** When the next command's byte was already queued,
  SI started the next command (lead-0 token N0) while NEND was still pending,
  and the modulator would have taken N0 first. That means no FFS. Fix: SI also
  needs `IDLE`.
- **Deadlock.** The command-end rows read the bit token N0/N1. In pncheck's
  loose timing the modulator could take that token first. Fix: the modulator's
  N0/N1 rows have `not T`. On the chip T lasts 1 clock and the token is taken
  thousands of clocks later, so this guard never delays the wire.

## How I checked the waveform

`check_wave.py` (in this folder) is my own decoder and limit checker. I wrote
it from TASK.md, not from the net. It works on the pin-8 trace from
`kit/run_handin.py --trace` and checks:
- every high half is 180-220 clocks and every carrier cycle is 396-404;
- every field stop (low time minus 200) is an FFS (21,600-22,400) or a write
  gap (6,000-6,800), and nothing else;
- the cycles between stops are 16 + 32k;
- there are at least 400 cycles of field before every FFS and after every
  command;
- the bits it decodes equal the bits TASK.md prescribes, parities included,
  for every message.

Runs, all OK, host rule OK:
- 8 hand-picked and random messages (write addr 5 / 0x12345678, login
  0xFFFFFFFF, protect 0, write addr 15 / 0x80000001, write addr 0 /
  0xFFFFFFFF, ...): 7.14 M clocks;
- 30 random messages: 26.08 M clocks;
- 3 messages on `--core plain` (sw/petri/model.py itself).

The measured levels are exact:
- carrier 200 high, 200 low;
- write gap low 6,600 clocks (6,400 off);
- FFS low 22,200 clocks (22,000 off);
- 416 cycles of field before each FFS (26 segments of 16).

As a negative test, flipping one data bit in the expected messages made the
checker report that command. Each command takes about 0.87 M clocks with the
idle field, so about 34 commands fit in the 30 M clock limit.

## Hard, missing or unclear in the manual; decisions

- **Getting a byte into a register from net logic (no XOR, sections 3.5 and
  7).** The manual has no example of computing a value in a channel register.
  I used a pin 0-7 that the net drives and a channel reads back (`in FB`),
  using rule 7 of section 4: read-back is 3 edges after the drive, so the CP
  shift waits `after 3`.
- **Spill into timed slots (8.6).** 34 undelayed rows spill into timed slots.
  The manual warns about priority. I relied on no priority at all.
- **The host-word rule and the command field.** The command is a string, so
  the host has to encode it somehow. I decided the datasheet's 3-bit command
  code C0..C2 counts as "the field as given". The command parity, and whether
  an address group follows, are worked out by the net from those bits. Packing
  the 4-bit address into the same byte is "splitting into bytes as you like".
- **Timing assumption.** The sequencer answers each REQ within about 10 clocks,
  and a bit lasts 12,800. If the host were later than about 4 bit times
  (about 50,000 clocks) with a data byte, the modulator would hold the field
  off at a bit boundary. bench.send pushes all 5 bytes as soon as there is
  FIFO room (reads are free), so this does not happen in practice.
- **Time before the net is loaded.** Before load the pin is low (no field)
  for about 49,500 clocks. I treat that as "field not yet on", not as a field
  stop. The first FFS comes after 416 cycles of field.
- **After finish().** The field keeps running (the idle and wait loop), as
  TASK.md allows. finish() returns when the stop bit's gap is over. The
  judge's 200,000 recorded clocks cover the 400-period (160,000-clock) minimum.
- **Places in two roles.** Section 8.3 does not say whether a place may be
  both an IN place and a test arc of the same row. I avoided it.
