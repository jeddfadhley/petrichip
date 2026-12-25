# XY2-100 transmitter on PetriChip (feat-safe)

## Claimed grade: pass

The host only pushes the message's two bytes: D15..D8 into D0_FIFO and D7..D0 into
D1_FIFO, so 2 host words per message (the limit is 6). `finish()` makes reads only.
The net makes the control bits, the 16 data bits (MSB first), the even parity, SYNC,
CLOCK and all the timing.

## Net (`xy2.pn`)

- Places: 21 of 32 (START IDLE A B H1 L1 H2 L2 H3a H3 L3 Hd0 Wd0 Ld0 Hd1 Wd1 Ld1 Hp Wp Lp E O)
- Rows: 27 of 40. Delayed rows: 15 of 24. Immediate rows: 12 of 16.
- Counters: 1 (n, reload 8, counts the bits of each byte).
- Channels: 2 (D0 = high byte, D1 = low byte, both `msb`).
- Pins: CLOCK 8, SYNC 9, DATA 10, all declared `low`. No reset(start_high).

Timing: one bit is 25 clocks (500 ns): CLOCK high 12 clocks (240 ns), low 13 (260 ns).
Every rise is a delayed row (`after L-1`). DATA (and SYNC) change one clock after the
rise, in an immediate hop. Each fall row is timed from the rise (`after H-2` after
one hop). So DATA is stable 11 clocks (220 ns) before each fall. Parity: places O/E
track whether the number of ones so far is odd. The frame starts at O because C0 = 1.
The bit1 rows of the data loop swap O and E. The parity bit is 1 in O and 0 in E, and
the row leaves O behind for the next frame. Between frames CLOCK waits HIGH in IDLE. A
frame starts when both FIFOs have a byte (`load D0`, then `load D1`, while CLOCK is
high). If bytes are already there, bit 1 falls 12 clocks after the ending rise, so
frames are exactly back-to-back. At start-up `START -> IDLE after 19` makes the one
rising edge needed before the first frame. CLOCK then stays high (>= 200 ns) until a
message arrives.

## pncheck (check_text, feat-safe)

states 110, dead markings 0, pin waits 33. PASS on 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, deadlock freedom and home state
`{IDLE O}`.

## How I checked the waveform

`check_trace.py` (in this folder) is a decoder I wrote from TASK.md. It reads the
`--trace` file and checks:
- 20 falls per message
- DATA/SYNC sampled just before each fall: control bits 0 0 1, the word equal to the
  message, even parity, SYNC high for bits 1-19 and low for bit 20
- high and low phases 200-300 ns (bit 1's high phase only >= 200 ns)
- rise-to-rise and fall-to-fall periods 490-510 ns, each with +-1 sample
- no DATA/SYNC change while CLOCK is low
- DATA/SYNC stable >= 100 ns before each fall
- CLOCK high at the end

Runs:
- `run_handin.py` with 67 messages (0xA001, 0, 0xFFFF, 0x8000, 0x7FFF, 1, 0xFFFE and
  60 random ones): host rule OK, OK from the checker. The host is slower than one
  frame per message, so CLOCK waits high 341 clocks between frames.
- A single message: OK.
- A test-only host in `.tmp/` that preloads two messages, which breaks the host rule on
  purpose: frames run back-to-back (fall-to-fall 25 clocks across frames). OK from
  the checker.
- `--core plain` gives the same trace as the C core.
- Negative test: with a wrong expected word, the checker reports a mismatch.

## Hard, unclear, or decided

- TASK.md "[edge]": does a DATA change on the same 20 ns sample as the CLOCK rise
  count as "at the rising edge"? I avoided the question: DATA and SYNC always change
  one clock after the rise (or during the wait high).
- The frame start waits for both bytes, one in each of two channels. It does not use
  one channel with two loads. With one channel, a late second byte would stall a
  frame with CLOCK low. Section 7.2 says `CH empty` cannot count bytes.
- Manual 3.5: `load` and `data` in one row send the old bit. The loads happen in IDLE
  and A, well before the data bits, so this does not matter here.
- I assumed the "high phase before bit 1" may include the start-up high time, and
  that the long start-up wait is not judged as a period (TASK.md: the high wait
  between frames may be long).
- Manual 8.2 says nothing on whether a row may guard and act on the same counter
  (`when n == 0 ... reload n`). The assembler and model accept it, and the run
  confirms it works.
