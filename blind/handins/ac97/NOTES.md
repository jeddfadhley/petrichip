# AC'97 controller (AC-link output frames) on PetriChip feat-safe

## Claimed grade: partial (with host help)

**Works (at 12.288 MHz, checked bit for bit):** streams of messages with **no PCM
entry**: `cmd` None, read, or write on any codec 0-3. Writes may be mixed in freely
with reads and empty frames, but a long unbroken run of writes is too slow
(see below).

**Fails, because of speed:** any stream where messages carry PCM values, except
very rarely. The reason is the host link, not the net. Every byte reaches the
chip as one 16-bit SPI write at clk/8: 128 clocks per byte inside a burst, plus 76
clocks per burst. A frame lasts 1041.7 clocks. Measured host time per message:

| message | host bytes (T + D) | host clocks |
|---|---|---|
| no command, no PCM | 4 | 588 |
| read command | 4 + 1 | 792 |
| write command | 4 + 3 | 1048 |
| one PCM value | 4 + 3 | 1048 |
| each further PCM value | +3 | +384 |

The FIFOs are 4 bytes deep, so the host can never be more than about one frame
ahead, and it cannot make up for messages that need more than 1041.7 clocks.
A full frame (238 payload bits) needs at least 30 bytes, which is 3,900 clocks or
more on SPI, almost 4 frames. No net can fix that. On any message mix with
PCM content the waveform breaks within a few frames: the net waits on an empty
FIFO, so frames are late and their bits are wrong. A random judge stream across
the full 12-238 bit range will therefore fail. For such traffic the honest
summary is **does not fit: speed (host SPI bandwidth)**.

The net itself handles **every** message type correctly. With a slower simulated
BIT_CLK (24.3 clocks per bit, so the host can keep up), random streams with all
12 slots in use, commands of both kinds and all codec IDs decode bit-exact
with no timing errors.

**Host help:** the host builds the 16-bit slot-0 tag word from the fields: the
frame-valid bit (command or any PCM present), the slot 1/2 valid flags (command,
write, codec 0 only), the PCM flags and the codec ID. It also sends the
"slot carries data" bits (command, write, PCM present) as two bytes. Everything
else is done by the net: every bit and its timing, SYNC, the slot layout, the
zero padding (12 zeros after the register in slot 1, 4 zeros after the data in
slot 2, 20 zeros for empty slots), MSB-first shifting, back-to-back framing, and
the start and stop of the stream.

**Host-word rule:** the host sends 3 bytes per PCM value. With 5 or more PCM values
that goes over `ceil(bits/8)+4`. Rather than break the rule, the host leaves the
last PCM values out (sends them as not valid). This affects only messages that
are hopelessly too slow anyway. The kit runner reports "host rule: OK" on every
run I made.

## Resources (feat-safe)

- Places: 32 of 32
- Rows: 37 of 40; delayed rows: 0. All rows are immediate and event-driven
  (`BCLK rise`). 21 of them fall into timed slots, and correctness does not depend
  on slot order (below).
- Counters: 7 of 8 (h 15, l 239, t 6, c7 7, c11 11, c3 3, c19 19)
- Channels: 3 of 4, all `msb`, fill pin 11 (an input that is never driven, reads 0):
  - D = 0: data bytes
  - T = 1: tagHi, tagLo, decA, decB
  - G = 2: one start byte
- Pins: BIT_CLK pin 0 (input, never driven: `z`, no action on it), SYNC pin 8,
  SDATA_OUT pin 9.

## How the net works

- **SYNC thread.** A rise row raises SYNC and loads tagHi into T, if T has a byte
  and the data thread has released T (`TFREE`). It counts 15 rises, then drops SYNC
  on the 16th, counts 239 more rises and becomes idle again. So SYNC is high for
  exactly 16 falling edges, and a new frame starts exactly 256 rises later if the
  next tag byte is already in the FIFO. If it is not there (after the last message),
  SYNC stays low.
- **Data thread.**
  - The tag is 16 bits shifted from T.
  - Then 12 slots. Each slot starts with a decision row that tests one bit of T
    (`T bit1` / `T bit0`, plus shift).
  - A slot with data loads D and shifts 8 bits, then:
    - slot 1: 12 more bits (zeros from the fill);
    - slot 2: loads the low data byte, then 12 bits;
    - PCM: loads, 8 bits, loads, 4 bits.
  - A slot without data shifts 20 zeros (D's register is always 0 between slots).
  - Every segment of N bits is a loop row (N-1 times, `c != 0`) plus an exit row
    (`c == 0`) that emits the last bit and reloads the next counter. Loads and
    decisions happen in the 3 clocks between rises.
  - Counter t counts the decision bits: 6 in decA, then decB is loaded, 6 more.
  - After the last decision, `PH2W -> TFREE` gives T back to the SYNC thread.
- **Pin timing.** Every pin change comes from a rise-guarded row. On the trace
  SYNC/SDATA_OUT change exactly 3 clocks after BIT_CLK rises: one clock after the
  fall, and 1-2 clocks before the next fall. Margins are 20 ns hold and at least
  20 ns setup, never on a fall clock.
- **Start.** The G byte is pushed after the first message's bytes are in place, so
  frame 0 does not start before its bytes have arrived.
- **Host pacing.** The host writes a FIFO byte only after the byte four places
  ahead of it has been popped. It knows when from its own clock: t0 (G lands, plus
  at most one BIT_CLK, taking the late bound) plus the frame layout at 50/12.288
  clocks per bit. It computes nothing about pin timing.

## pncheck (`check_text(text, PRESETS["feat-safe"])`)

```
states 167051, dead markings 0, pin waits 150529
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {S_IDLE TFREE WAITGO C1}
```

Without the `home` line the home check fails only because of the one-shot start
place `S_INIT`, which is intended. Rows that share an IN place always have
exclusive guards: opposite counter tests, `bit1`/`bit0`, `PH2`/`not PH2`, or the
context places C1/C2/CP. So priority never matters.

## How I checked the waveform

`kit/run_handin.py` has no BIT_CLK source; TASK.md says the judge's codec supplies
it. So I wrote `.tmp/sim.py`, which uses the same blindkit glue and host-word rule
as the runner and adds:

- **A codec model.** BIT_CLK on uio 0 rises at floor(k*4.069+phase), so the gaps
  are 4 or 5 clocks with the 5s spread evenly, and it is high for 2 clocks. I ran it
  at several phases.
- **A decoder written from TASK.md.**
  - It finds the BIT_CLK falls, flags any SYNC or SDATA_OUT change on a fall clock,
    and samples both pins at each fall.
  - It finds frames by the SYNC rise and checks the SYNC high length (16) and the
    period (256).
  - It takes the 256 bits after the first SYNC-high sample and compares them with a
    frame built independently from the message: tag rules, slots 1 and 2 for
    primary and secondary codecs, and PCM.
  - It also checks that the number of frames equals the number of messages, with no
    extra SYNC.

Results:
- 200 to 300-frame streams with no PCM (no command, reads, mixed writes, all
  codecs): every frame bit-exact, 0 timing errors, host rule OK.
- The same on `--core plain` for a short run.
- Heavy random streams with BIT_CLK slowed to 24.3 clocks: 0 wrong frames.
- At 12.288 MHz, streams of writes only or of one PCM every frame drift late after
  about 10-20 frames, as the table above predicts.

## Hard, missing or unclear in the manual

- **There is no "FIFO not empty" guard** (sections 3.1, 8.3). Only `empty` exists,
  and `load` doubles as the non-empty test. That forced the "more frames?" test
  into the SYNC-start row that loads T, and with it the `TFREE` token, so that
  pncheck can prove channel exclusion.
- **32 places is the binding limit** (section 1). The net uses all 32. Packing PCM at
  2.5 bytes, or making the tag in the net, would have needed more places.
- **Write landing times** (section 9.5). "About 200 clocks per access" is all the
  manual gives. I measured from the bench code that a FIFO word lands about
  195 + 128*i clocks after a burst starts. The manual does not give this, and host
  pacing depends on it.
- **Shift fill** (sections 7.1, 5.1). That an undriven `ui_in` pad reads 0, so it
  can serve as the zero fill for `shift`, is only stated in the bench example
  (section 9.1 `pins_in`), not in section 5.
- **Undelayed rows in timed slots** (section 8.6). The manual warns about more than
  16 of them; I made sure no correctness depends on priority.

## Decisions I am unsure of

- Whether the judge counts building the tag word on the host as acceptable host
  help, or as "protocol work". I claim it as host help.
- Pacing FIFO writes by predicted pop times, instead of status polls (each poll
  costs 204 clocks, which this link cannot afford). It is flow control only; all
  pin timing comes from the net and BIT_CLK.
- Leaving out PCM values that would exceed the host-word limit (only for 5 or more
  PCM values, which are far too slow anyway).
- The first frame's SYNC rises one BIT_CLK before slot 0 (SDATA_OUT is 0 during
  that bit). Between and after frames SDATA_OUT is low.
