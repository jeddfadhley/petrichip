# Microwire (93LC46B x16) on PetriChip feat-safe: notes

## Claimed grade: pass

All seven instructions, all fields. The host passes only the message's fields:

- the 8 payload bits as one byte into D0: 2 opcode bits and 6 address-field bits,
  as Table 2-2 / TASK.md list them (READ/WRITE/ERASE carry `addr`; EWEN, EWDS,
  ERAL and WRAL carry their fixed 11/00/10/01 + 0000). Turning the `cmd` name into
  those 2+2 bits is a table lookup on the host. It is the only thing the host
  "computes", and I count it as passing the field: TASK.md says the 8 payload bits
  *are* the opcode and address field. If the judge disagrees, call it "pass with
  host help: the host maps cmd to its Table 2-2 opcode bits".
- WRITE/WRAL: `data` as two bytes (high, low) into D0.
- READ: `words` (1..4), unchanged, into counter 1's reload register (COUNTER+1).

Host words per message: EWEN/EWDS/ERAL/ERASE 1 (limit 5), WRITE/WRAL 3 (limit 7),
READ 2 (limit 6), finish 0 (limit 4). send() first waits (with free reads) until
D0's TX FIFO is empty, so the previous message's header has been taken and its
copy of the reload register made. finish() waits (reads only) until the marking
is just {IDLE} and D0 is empty, which means the last CS has fallen.

The net does all of the following itself: the start bit, decoding the opcode to
know what follows the header (nothing, 16 data bits, or 16 x words read clocks
with DI low), all SK/CS/DI timing, and the ready/busy wait.

## Resources (feat-safe)

- Places: 32 of 32 (all of them).
- Rows: 31 of 40. Delayed rows: 15 of 24 (slots 0-14). Immediate: 16 (24-39).
- Counters: 3 (m = bits left in byte, w = READ words, b = clocks left in a read word).
- Channels: 2. D0 (msb, `bridge`) shifts the bits out on DI. One `push D0` right
  after the header is loaded copies it through the bridge into D1's TX FIFO.
  D1 (msb) is then loaded and shifted by the decoding rows only.
- Pins: CS 8, SK 9, DI 10 (all `low`), DO = uio pin 0 (input only, never driven).

## pncheck (check_text, PRESETS["feat-safe"])

    states 297, dead markings 0, pin waits 18
    PASS 1-safety, pin-driver exclusion, counter-action exclusion,
         channel-action exclusion, deadlock freedom, home {IDLE}

## Timing (50 MHz, 20 ns)

- SK high 15 clocks (300 ns, >= 250), SK low 15 clocks (300 ns, >= 200), period 600 ns (1.67 MHz).
- DI changes 1 clock after each SK fall: setup 14 clocks (280 ns), hold 16 clocks (320 ns).
- CS rises with SK low. 100 clocks later DI goes high (start bit). Then the net waits
  for DO to read high for 10 clocks in a row, then makes the first SK rise:
  TCSS >= 112 clocks (2.24 us).
- Last SK fall to CS fall: 10 clocks (TCSH >= 0, SK low). CS low >= 21 clocks (420 ns >= 250).
- Busy: I use ready/busy polling **at the start of the next instruction's own
  CS-high period**. CS goes high, DO is ignored for 2 us (status valid time;
  the datasheet's TSV is 500 ns or less as I remember it), then the start bit is
  clocked only once DO has read high for 10 clocks. So there is exactly one
  CS-high period per message, and the start bit always comes after the end of
  any write cycle, whether writes were enabled or not. A long CS-high period with
  no SK pulses before the start bit is how the datasheet's polling works.

## How I checked the waveform

`check_wave.py` (in this folder) runs handin.py through kit's `blindkit.run`
(the judge's host-word rule) on the model, with my own 93LC46B model on uio[0].
That model gives a dummy 0 and then data on READ. Its busy times are exactly
6/6/15 ms, measured from CS falling, and only while EWEN is in force. While busy
it drives DO low when CS is high, after a configurable status latency; DO is
released before that. It flags any SK rise while busy. An independent decoder
of the recorded pins (every clock) checks:

- one CS-high period per message;
- the exact DI bit string at each SK rise against TASK.md (start, opcode,
  address/X bits, data, 16 x words zeros);
- SK low at each CS edge, and SK never moving while CS is low;
- the SK period, high and low times, TCSS, TCSL and the DI window of ±5 clocks
  around each rise;
- the busy rule (start bit >= TWC/TEC/TWL after CS fell, while enabled).

Runs: a fixed set of 11 messages (every command, READ of 1/2/4 words, a WRITE
after EWDS) and random sets of 15 to 40 messages, with status latency 0 to
90 clocks. All gave 0 errors and the host rule OK. The longest run took 4.4 M
clocks, under the 10 M limit. With only 60 clocks of pre-poll wait, a 70-clock
latency failed, which shows the check works; that is why the wait is now 100.
I also ran `kit/run_handin.py` (fast and plain cores; same clock count) and read
the start of the trace by hand.

## Hard, missing or unclear in the manual

- §7.3 bridge: it was not clear at first that a bridged `push` is the only way
  to copy a byte inside the net. I needed it because a data guard tests only the
  end bit (§3.5), and shifting to read later bits would destroy the bits still
  to be sent.
- §6: counters compare only with 0, so "which bit position am I at" cannot come
  from the bit counter. I used places for the opcode decode instead.
- §5.3 / §9.5: the manual does not say what DO reads before a net drives
  anything. I assumed the bench's pull-up (`resolve` in petribench) is high.
- 32 places is exactly enough. A further feature would need fewer decode places.
- TASK.md does not say how much latency the judge's EEPROM model has between CS
  rising and showing "busy" on DO. I decided to wait 2 us. If the model took
  longer than about 2.2 us, the start bit could come too early.
- Unsure: whether the judge's decoder accepts the polling inside the
  instruction's CS-high period (a long CS high before the start bit). TASK.md
  explicitly allows "CS high with no SK pulses" polling and demands one CS-high
  period per message, so this is how I read it.
