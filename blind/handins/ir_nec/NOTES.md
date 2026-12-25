# NEC IR transmitter on PetriChip (feat-safe)

## Claimed grade: pass

The host only pushes the three fields, address, command and repeats, as
three bytes into D0's TX FIFO. That is 3 host words per message, and the
limit is 7. `finish()` writes nothing. It only reads D0_CFG and MARK until
the FIFO is empty and the net is back in `S_IDLE`. The net does everything
else: the inverted bytes, LSB-first bits, the carrier, every mark and space,
the repeat count and the 108 ms frame cycle.

## Resources (ir_nec.pn)

- Places: 32 of 32 (all of them).
- Rows: 36 of 40.
  - 20 delayed rows (`after N`).
  - 16 undelayed rows in the immediate slots. None spilled into timed slots.
- Counters: 5.
  - cm: carrier cycles per short mark, reload 20.
  - co: short marks per 9 ms mark, reload 15.
  - cb: bits per byte, reload 8.
  - ct: frame timer steps, reload 99.
  - rep: repeat codes still to send, reload 0, counted up with `inc`.
- Channels: 2.
  - D0, lsb, with `bridge`: bytes from the host.
  - D1, lsb: gets a copy of each address or command byte through
    `push D0`. The inverted byte is sent from D1 with the bit tests swapped
    (`bit1` gives a short space, `bit0` a long one).
- Pins: pin 8 (LED) only, `low` at load.

## How it works

- **Carrier.** P = 1328 clocks (37.65 kHz), high for 443 clocks (duty 1/3).
- **Short mark.** 21 carrier cycles = 27,888 clocks = 557.8 µs (−0.84 %).
- **9 ms mark.** 16 short marks back to back, with one extra clock at each
  join: 8.924 ms (−0.84 %).
- **Spaces.** Timed in clocks so that each bit time is exactly 1.125 ms or
  2.25 ms. The header space is 4.5 ms and the repeat space 2.25 ms, both
  exact.
- **Frame timer.** A separate counter loop (100 × 54,000 clocks) starts on
  the edge of each frame's or repeat code's first rising edge. The next
  repeat or frame starts on the clock after it ends, so start to start is
  exactly 108.000 ms.
- **Repeat count.** Bits 0 and 1 of the repeats byte are added into the
  counter `rep` with `inc`.

## pncheck (check_text, feat-safe)

There are 450,060 states, 0 dead markings and 40 pin waits. These checks
PASS:

- 1-safety
- pin-driver exclusion
- counter-action exclusion
- channel-action exclusion
- deadlock freedom
- home `{S_IDLE FT_DONE}`

## How I checked the waveform

`check_nec.py` (in this folder) is my own decoder, written from TASK.md. It
reads the trace from `kit/run_handin.py --trace`, groups pulses into marks
(a low gap over 80 µs ends a mark), and measures each mark from its first
rise to one period after its last rise. It then checks every limit in
TASK.md:

- the carrier period is 1250-1382 clocks;
- the LED is never on longer than one carrier period;
- each mark and space is within ±(5 % + 26.3 µs);
- each repeat code starts 108 ms ±5 % after the previous start;
- each frame starts at least 102.6 ms after the previous start;
- the inverse bytes are correct;
- the decoded sequence equals the messages.

Runs:

1. **Fast core.** 8 messages: 0x04/0x08 r=1, 0/255 r=0, 255/0 r=3, and 5
   random ones. Everything decodes and the result is OK. The carrier is
   1328-1329 clocks, the worst duration error is 0.85 %, and every start to
   start is 108.000 ms.
2. **Plain core** (`--core plain`, the Python model). 1 message, r=2. Same
   result.

The LED is low from reset until the first frame and after the last one.

Note: 8 messages with repeats take about 90 M clocks (1.8 s), more than the
runner's default `--max` of 50 M. I ran with `--max 200000000`. That length
comes from the protocol (108 ms per frame or repeat code), not from the net.

## Hard, missing or unclear in the manual; decisions

- **No inverter or byte copy (sections 3.5, 7).** I used the bridge (7.3)
  to copy the byte into D1 and swapped the bit tests for the inverted
  bytes. The manual never shows this use of the bridge (a channel feeding
  its own net), but 7.3 allows it.
- **One reload value per counter (section 6).** I could not pick 21 or 342
  cycles from one counter, so the 9 ms mark is 16 × 21 cycles. To balance
  the error I took P = 1328 instead of 1316 (38.0 kHz). The carrier is then
  −0.9 % and the marks −0.84 %, all well inside ±5 %. A decision, not an
  exact match.
- **Rows that need start values (section 6).** Counters are 0 after reset
  and a load sets only the reload registers. So I added two start-up rows
  (INIT) for cm and co, and the frame timer starts marked so that it
  reloads ct itself.
- **Repeats byte.** The task does not say how the host should pass it.
  I pushed it as a third FIFO byte. Writing the COUNTER reload register
  would also be allowed, but it could race with a message still on the
  wire.
- **Time between messages.** I start a new frame as soon as possible:
  108 ms after the previous start. Nominal NEC asks for exactly that.
- **Not clear in the manual (section 3.2, rows sharing an IN place).**
  Whether a row's age keeps counting when another row with the same IN
  place is enabled. I only used rows on one place with opposite guards, so
  it does not matter here.
