# guess_bitrate: MIDI-rate UART 8N1 (31250 baud) transmitter

## Grade claimed: pass

The host only pushes the raw message bytes into D0's TX FIFO. That is one host
word per byte, so a message of n bytes uses n words against a limit of n + 4.
finish() uses 0 words. The net makes every start, data and stop bit and all
their timing. The host does no protocol work.

## Resources (feat-safe)

- Places: 3 (IDLE, DATA, STOP)
- Rows: 4. Three are delayed rows (slots 0-2). `IDLE -> DATA` is immediate (slot 24).
- Counters: 1 (counter 0, reload 8)
- Channels: 1 (D0, lsb first)
- Pins: engine pin 0 = uio[0]. It is push-pull (`high` at load). Before the
  load it floats and the pull-up holds it high.

The net is the manual's section 10.1 UART transmit with B = 1600:

- The start bit lasts 1600 clocks.
- Each data bit is one `DATA -> DATA after 1599` firing.
- The stop bit is `DATA -> STOP after 1599`, then `STOP -> IDLE after 1598`,
  plus the one-clock hop of the next `IDLE -> DATA`.

So the stop bit is exactly 1600 clocks when bytes run back to back, and the
frames start exactly 16000 clocks apart.

## pncheck (check_text, PRESETS["feat-safe"])

11 states, 0 dead markings, 1 pin wait (IDLE waiting for a byte). PASS on
1-safety, pin-driver exclusion, counter-action exclusion, channel-action
exclusion, deadlock freedom and home-state reachability.

## How I checked the waveform

I wrote `.tmp/check.py`, a strict decoder written from TASK.md. It checks
that:

- the line is high at clock 0;
- every edge inside a character is at an exact multiple of 1600 clocks after
  the start bit's fall;
- each of the 10 bit cells is constant over its full 1600 clocks;
- the start bit is 0 and the stop bit is 1;
- frames start at least 10 bit times apart;
- the decoded bytes equal the sent bytes, in order.

I ran it on traces from `kit/run_handin.py --preset feat-safe --tail 0`:

- 17 messages (64 bytes: edge values 0, 255, 0x55/0xAA, the example
  [248, 240, 252], 8-byte messages, random bytes). All bytes were right, all
  start-to-start gaps were exactly 16000 clocks, and the host rule was OK.
- One 1-byte message. The plain Python core (`--core plain`) gave a
  byte-identical trace to the default C core.

Even with a tail of 0, the recording ends after the last stop bit. finish()
waits, using reads only, for an empty FIFO and IDLE marked, then adds 1600
clocks of margin.

## Hard, missing or unclear; decisions

- The judge's tail length is unknown. So I made finish() wait itself until the
  last stop bit is over, rather than relying on the tail.
- Section 5.3/5.1: pins 0-7 float after reset, and the task's pull-up keeps
  uio[0] high. So `reset(start_high=True)` is not needed; it only affects pins
  8-14. I chose push-pull `high` over `z1` (open-drain idle). Either is allowed
  by TASK.md, and push-pull gives clean edges.
- Section 9.7 says the chip does not clear shift registers or ages on load.
  This does not matter here: setup() loads once after reset, and every frame
  starts with `load`.
- In finish(), I read TX-empty before MARK. If both are true, no byte can be
  left half-sent, because `load` takes the IDLE token for the whole frame.
- `bench.send` reads STATUS (TX full) before each push, so a push is never
  dropped by the 4-byte FIFO. Those reads are free.
- Heredocs could not be used in this sandbox. That is not a manual issue.
