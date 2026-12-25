# LPC host (I/O and memory read cycles), PetriChip feat-safe

## Claimed grade: pass

The net makes every LCLK, LFRAME# and LAD level and all timing. The host only
pushes the message's fields: the address bytes (MSB first) into D0, then one
byte for the cycle field (0 = io, 1 = mem) into D1. Words per message: 3 (io,
limit 7) and 5 (mem, limit 9). finish() only reads (MARK, D1_CFG). setup()
does nothing but `bench.load()`.

## Resources (lpc.pn)

- Places: 29 of 32. Rows: 30 of 40. Delayed rows: 8 (slots 0-7), all `after 1`
  (the 2-clock LCLK high phase or LCLK loop).
  The other 22 are undelayed; 16 sit in the immediate slots and 6 spill
  into timed slots 8-13. No two rows compete for one token, and the rows
  that share an IN place have guards that exclude each other, so slot
  order does not matter.
- Counters: 2. n (0, reload 4) counts address nibbles per pass. A memory read
  makes a second pass through a MEMF token. m (1, reload 6) counts the LCLK
  clocks after the host's TAR clock.
- Channels: 2. D0 msb: the address. Each nibble goes out as 4 rows
  `LADk data D0, shift D0`, k = 3..0. D1 lsb: the cycle byte. Its bit 0
  picks the branch (`D1 bit1/bit0`) and goes onto LAD2 in CYCTYPE (0000 or 0100).
- Pins: LAD0-3 = 0-3 (start `z`, driven push-pull while the host owns the bus,
  `release` after TAR1), LFRAME# = 8 (high), LCLK = 9 (low). Pins 8-14 start
  low after reset (no `start_high`), so LFRAME# is low until load ends. There
  is no LCLK edge before then.

## pncheck (check_text, feat-safe)

states 80, dead markings 0, pin waits 7. PASS on all of these: 1-safety,
pin-driver exclusion, counter-action exclusion, channel-action exclusion,
deadlock freedom, and home {IDLE}.

## Timing per LCLK clock (E = the edge that raises LCLK)

E: LCLK high. E+1: LFRAME# change, if there is one. E+2: LCLK low. E+3...:
LAD rows, one per clock. Then LCLK goes high again. So the high phase is
always exactly 2 chip clocks, and the low phase is 2 to 5. A cycle is one
preamble clock (LFRAME# falls on its 2nd high clock, then LAD goes to 0000),
then START (LFRAME# rises on its 2nd high clock), CYCTYPE, 4 or 8 ADDR, and
TAR1 (1111 driven, released in the following low phase). Then come 6 more
clocks for TAR2, SYNC, DATA, DATA, TAR, TAR. After that LCLK stops low and
the net returns to IDLE, where it waits for the next cycle byte.

## How I checked the waveform

`check_lpc.py` (in this folder) runs handin.py through kit/blindkit.run, which
is the judge's glue and applies the host-word rule. It adds my own LPC
peripheral model on LAD: it samples on rising LCLK, drives on falling LCLK,
and answers with SYNC 0000, 2 DATA nibbles and TAR 1111. It records every
clock and checks these things:
- every LCLK high phase is exactly 2 chip clocks and every low phase at least 2;
- LAD changes only when LCLK is low in both the clock before and the clock of the
  change;
- LFRAME# changes only on the 2nd clock of a high phase;
- the decoded rising-edge sequence: START 0000 (LFRAME# low), CYCTYPE
  0000/0100, the address MSB nibble first, TAR 1111 1111, SYNC 0000 from the
  peripheral, and LFRAME# high for all 12/16 clocks.

The decoded messages must equal the sent ones. Results: 306/306 and 106/106
random messages plus edge cases (0, 0xFFFF, 0xFFFFFFF0, ...), no errors, and
STATUS 0x0004 (no faults). I also ran it on the plain Python core (12/12) and
ran kit/run_handin.py (host rule OK, 5/3 words). I looked through its --trace
by hand.

## Hard, unclear, or decided while unsure

- Inside one low phase LAD passes through intermediate values while the 4
  bit rows run, for example 3 then 2 before it settles. TASK.md only
  restricts *when* LAD may change (only while LCLK is low), so I accepted
  this. A judge that wanted one change per low phase would need 4 channels
  and so 4x the host words. That does not fit the word limit.
- "LAD changes only while LCLK is low": I read this strictly. A change must
  not show in the same clock as the falling edge, so the first LAD row is at
  E+3, one clock after LCLK low.
- The cycle field goes over as a byte 0/1. I treated this as passing the
  field, not protocol work: the net makes the 0100 nibble and picks the
  4 or 8 nibble count itself.
- Manual 5.3 / bench: before load, pins 8-14 are low, so LFRAME# is low with
  LCLK stopped low. I judged this harmless, because there is no rising edge.
  start_high would instead leave LCLK high before load (clock stopped high).
- Manual 8.6: with more than 16 undelayed rows, some spill into timed slots.
  It is clear, but easy to miss. I made sure my net does not depend on
  priority.
- Manual 3.5 says a `shift` fills the register from the channel's input pin.
  Both channels name LAD0 only because every channel needs an input pin.
  The filled bits are never sent.
- I could not test against the RTL here, only the reference model (fast and
  plain cores).
