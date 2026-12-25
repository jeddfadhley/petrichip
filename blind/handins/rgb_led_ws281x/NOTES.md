# WS2812B transmitter on PetriChip (feat-safe)

## Claimed grade: pass

The net makes every bit and all of its timing. For each message the host does two things:
- it writes one COUNTER reload register (counter 1) with the message's byte count, 3 x pixels. That is the message's length, passed as it is.
- it pushes the colour bytes into D0's TX FIFO in wire order G, R, B. This only puts the fields in order. It is not protocol work.

That is 3n+1 host words per message, against a limit of 3n+4. finish() writes nothing.

## Resources
- Places: 7 (IDLE, S1, HI, LOW1, LOW0, NB, RST)
- Rows: 11. 7 of them are delayed (slots 0-6) and 4 are immediate (slots 24-27).
- Counters: 2. `n` (counter 0, reload 8) counts the bits of a byte. `m` (counter 1) counts bytes, and the host sets its reload value for each message.
- Channels: 1 (D0, msb first). Pins: 1 (DIN = pin 8 = uo_out[0], starts `low`).

## Timing (clocks of 20 ns)
- T0H 20 (400 ns), T0L 43 (860 ns), T1H 40 (800 ns), T1L 23 (460 ns). Every bit lasts 63 clocks, including the bit at a byte boundary: the hop through NB is subtracted (`after T-2`).
- RESET: `RST -> IDLE after 2999`, so the line is low for at least 3000 + T_L clocks (about 60 us) after the last bit. The limit is 2501 clocks.

## pncheck (check_text, feat-safe)
6403 states, 0 dead markings, 2304 pin waits. Everything passes: 1-safety, pin-driver exclusion, counter-action exclusion, channel-action exclusion, deadlock freedom and home {IDLE}.

## How I checked the waveform
`.tmp/check.py` makes random messages. They always include the TASK.md example, all-zero and all-0xFF frames, and frames of 1 and 64 pixels sent back to back. It runs `kit/run_handin.py --trace` and decodes pin 8 from TASK.md alone:
- it classifies each high pulse as a 0 or a 1 by the limits,
- it checks every low time inside a frame against T0L and T1L,
- it splits frames at lows of 2501 clocks or more,
- it compares the bits with G,R,B MSB-first per pixel, in list order.

I ran 5 seeds with 6-8 messages each, 37 frames in all. Every frame decoded exactly and no error was found. The measured values were always exactly T0H=20, T0L=43, T1H=40, T1L=23, and RESET was at least 3025 clocks. The host rule was OK every time. The C core and `--core plain` (model.py) gave identical traces.

## Decisions and doubts
- **End of frame.** `CH empty` cannot tell the end of a frame from a late host (manual 7.2). So the byte count goes into the reload register of `m`, which the host may write in send().
- **Writing the reload register.** It must not be overwritten before the previous frame has copied it, and that frame's start row only fires when its first byte is there. So send() first waits, using free reads, until D0's TX FIFO is empty. Then all bytes of the previous message have been loaded and its frame has started.
- **Host speed.** One byte takes 504 clocks on the wire. bench.send() spends about 408 clocks per byte (one STATUS read and one push), so the FIFO never runs dry inside a frame. The margin is about 100 clocks per byte. If the host were slower, DIN would stay low too long in the middle of a frame. The net cannot prevent that.
- **Manual.** The data guard `bit1`/`bit0` tests the end bit before the edge, and it is not stated plainly that it sees a newly loaded byte one edge after the `load` (3.5 implies it). I relied on it, and the model confirms it. Section 7.2 does say to "send the length first", but not that a counter cannot be loaded from a byte. The host-written reload register is the only way to pass a count, and the manual's text does not say so.
