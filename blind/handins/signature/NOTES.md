# signature: HP 5004A signature-analysis stimulus on PetriChip (feat-safe)

## Claimed grade: **pass**

The net makes every START/STOP/CLOCK/DATA edge. For each message the host writes
`N & 0xFF` and `N >> 8` into two counter reload registers (that is the field N
split into bytes), then pushes the `ceil(N/8)` data bytes into D0_FIFO. That is
`ceil(N/8) + 2` host words per message (limit `ceil(N/8) + 4`), and 0 in finish().
The host does nothing else: it computes no bit timing and no signature. Reads
(free) are used only to wait until the previous window is over before it rewrites
the reload registers.

## Resources (net `signature.pn`)

- Places: 15 (IDLE S1 S2 PRE PREH CHK CHKH BORROW SEND BIT RISEW HIGH CL1 CL2 CL3)
- Rows: 18, of which 6 are delayed (slots 0-5) and 12 immediate (slots 24-35)
- Counters: 3. K (0) = bits left in the current byte, reload 8. LO (1) and HI (2)
  = N's low and high byte, reload registers written by the host for each message.
- Channels: 1 (D0, msb first; its `shift` input pin is unused)
- Pins: START 8, STOP 9, CLOCK 10, DATA 11, all declared `low`. No reset(start_high).

## How it works

Per message: IDLE waits for the first byte (`load D0`, reload K), then reloads LO
and HI. Then come these rising CLOCK edges:
1. pre-edge: START, STOP and DATA all low (so START is seen low before the window);
2. opening edge: START high (set at the previous CLOCK fall), DATA = bit 0;
3. one edge per further bit. START drops at the first CLOCK fall and DATA is set
   from the shift register (`DATA data D0, shift D0`);
4. closing edge: STOP high and DATA low, set when the 16-bit count HI:LO reaches
   0. STOP drops at the following CLOCK fall, and then all four pins are low.

The length count: `LO != 0` sends a bit and does `dec LO`. If `LO == 0`, `HI != 0`
does `dec HI` and then a bit with `dec LO` (0 -> 255). `HI == 0` closes the window.
A new byte is loaded whenever K reaches 0, so exactly ceil(N/8) bytes are used. If
the host is late with a byte, CLOCK simply stays low. The spec has no minimum
clock rate (static operation).

Timing at 50 MHz: CLOCK is high for 4 clocks (80 ns) and low for at least 5 clocks
(100 ns). Rise to rise is at least 9 clocks (180 ns, at most 5.6 MHz). START, STOP
and DATA change only at a CLOCK fall or 2 clocks before a rise, never on the clock
of a rise. Worst case measured: 11,000 messages of 1 bit took 11.27 M clocks
(limit 20 M). 11,000 bits in large messages take about 0.63 M clocks.

## pncheck (`check_text(text, PRESETS["feat-safe"])`)

states 11, dead markings 0, pin waits 2. PASS for 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, deadlock freedom and home
`{IDLE}`.

## How I checked the waveform

`check.py` (in this folder) is my own decoder, written from TASK.md. It rebuilds
every clock from the `--trace` file and runs the window state machine: open on
START rising between edges, close on STOP rising, START seen low after a close.
It checks:
- the bits of each window against the message, plus a 16-bit signature
  (x^16+x^12+x^9+x^7+1);
- each CLOCK high and low pulse is at least 3 samples, and rise to rise is at
  least 5;
- START and STOP at every rise, and DATA at rises inside a window, are unchanged
  on the rise sample and the sample before. This is stricter than TASK.md.
- the pins are low before the first window and at the end;
- the run is under 20 M clocks.

Test sets:
- N = 1, 2, 3, 7, 8, 9, 10 (the TASK example 0xA5 0x40), 15, 16, 17, 255, 256,
  257, 511, 512, 513, 1000 and 4096;
- three random sets of 11,000 bits;
- 11,000 messages of 1 bit.

All were OK, with host rule OK. The plain Python core gives a trace that is
byte-identical to the fast core's. Mutation tests showed the decoder flags H = 2
(pulse too short), L = 1 (DATA changes one clock before the rise, which my
stricter rule flags) and a wrong data bit. I did not check my signature routine
against a published HP value (I had none), but the bits themselves are compared
directly.

## Decisions I was unsure of

- **The extra CLOCK edge before each window.** TASK.md wants START seen low at an
  edge after the previous close, and START low at the edge before an opening.
  So I put one CLOCK pulse with START, STOP and DATA low before every window,
  including the first. During that pulse CLOCK is high while "between windows".
  I read "all four low between windows" as the idle level, because TASK.md
  itself says CLOCK edges outside windows count for the START/STOP rules.
- **Passing N through COUNTER reload registers.** I counted this as "split into
  bytes": the low and high byte of N, unchanged.
- **Waiting for IDLE before rewriting the reloads.** The reload registers are
  shared, so send() polls MARK (free reads) until the previous window has ended.
  This serialises the messages, but there is time enough (see above).
- **DATA at the closing edge.** DATA at the close is not
  taken, so I drive it low there and keep it low between windows.
- **Setup margin.** I used 2 clocks, not the minimum 1, for safety on the RTL rerun.

## Manual: hard, missing or unclear

- §9.1: `a.symbols["places"]` is padded with `None` to 32 entries. The manual
  does not say so, and my first `len()` check was wrong because of it.
- §5.3 / §9.5: it is clear that a host write to the COUNTER address sets the
  reload register and not the value, but nothing says whether a reload register
  written while a row reloads at the same edge gives the old or the new value. I
  avoided that case by waiting for IDLE.
- §7.1: a channel used only for sending still has an input pin (default pin 0)
  that `shift` samples. That is harmless here, but the manual could say so for
  transmit-only channels.
- §8.4/§12: `after L-1` with L = 1 is fine, but `after -1` is an assembler error
  ("delay -1 does not fit"). That is obvious, but worth one line in the
  "Getting a wait right" table.
- The manual was enough for this net. Sections 3.2, 3.5 and 10.4 (SPI controller)
  gave the exact clock counts I needed.
