# tdm_audio on PetriChip (feat-safe): NOTES

## Claimed grade: does not fit — speed (host bandwidth / on-chip buffering)

The signalling fits the chip. The data rate does not. TDM16 at 4 chip clocks
per bit uses one byte every 32 clocks, and a message must stream without a
break for 1024 clocks per frame (up to 6144 clocks). The host can feed the chip
at most one byte every ~128 clocks (an SPI burst to one FIFO: 16 SPI bits at
clk/8). A single `push`, which is what round-robin over the FIFOs needs, takes
~204 clocks. The chip can hold 4 TX FIFOs x 4 bytes + 4 shift registers =
20 bytes ahead of the wire. Even a 1-frame message (32 bytes) needs
20 + 1024/128 = 28 < 32 bytes, so the clock must stop inside the frame. Every
message is at least one frame, so **no message can be sent within the
timing rules**. That is why I do not claim "partial".

The 8 counter reload registers (writable in send()) plus the 8 counter values
would add 16 bytes of storage. But a counter can only be tested against 0, so
turning a counter value into 8 serial bits needs a count-down decoder with
loop counters. That does not fit the 40 rows next to the stream net, and it
would still cover only 1-frame messages (2 frames need 64 bytes; at most
~52 can be delivered). I did not try it.

## What the hand-in does

- `tdm.pn`: a complete TDM16 master: BCLK (pin 8), FS (pin 9), SD (pin 10).
  - 4 clocks per bit: rise at phase 0, SD changes at phase 1 (20 ns after the
    rise), fall and any FS change at phase 2, byte bookkeeping at phase 3.
    High 2 clocks, low 2 clocks, period 80 ns.
  - The bytes of a frame are spread round-robin over D0..D3 (msb-first
    channels). A channel reloads its shift register as soon as its byte is
    sent.
  - Counter `n` counts the bits in a byte. Counter `g` counts the bits of a
    frame and reaches 0 in bit 254. There the net decides:
    - If the next frame's first byte is already in D0, FS goes high for the
      rise of slot 16's LSB and the stream goes straight on.
    - If not, the stream stops after slot 16's LSB. It starts again with a
      lead-in bit (FS high, slot 1's MSB set up on SD) once D0 and D3 are
      loaded.
  - When a byte is late (underrun), the net holds BCLK high until the byte
    arrives. The data stays correct, but the bit-clock period is broken.
- `handin.py`: setup() loads the net. send() splits each sample into high
  and low byte (`s & 0xFFFF`) and pushes byte i of a frame to FIFO i mod 4:
  exactly 32 words per frame, within the 32F+4 limit. It reads D_CFG (free)
  only when its count of free FIFO slots reaches 0. finish() polls MARK and
  D_CFG (reads only) until the net is idle with all FIFOs empty.

## Resources

- Places: 22 of 32
- Rows: 24 of 40, 1 of them delayed (`LA -> Q0 after 1`)
- Counters: 2 (`n` = 0, `g` = 1)
- Channels: 4 (D0..D3, msb)
- There are 17 undelayed rows, so one spills into a timed slot (manual 8.6).
  No row depends on priority: every pair of rows sharing an IN place has
  guards that exclude each other.

## pncheck (check_text, feat-safe)

8812 states, 0 dead markings, 272 pin waits. Every check PASSes:
- 1-safety
- pin-driver exclusion
- counter-action exclusion
- channel-action exclusion
- deadlock freedom
- home {IDLE T0 E0 E1 E2 E3}

## How I checked the waveform

`.tmp/check.py` is my decoder, written from TASK.md:
- It finds BCLK rises and samples FS/SD from the clock before each rise.
- A frame is the 256 bits after a rise with FS high.
- It checks: FS high only at that one rise per frame; no SD/FS change on a
  rising edge; changes at most 3 clocks (60 ns <= 0.8T) after a rise; high and
  low time >= 2 clocks; per-bit periods; lines low at clock 0.

1. Ideal host (`.tmp/fast.py`, plain model, FIFOs refilled instantly), 5 random
   seeds of 4 messages of 1..6 frames, with gaps of 0 and several thousand
   clocks between messages. Result: every frame is decoded exactly and in
   order, every period is 4 clocks, frames inside a message are exactly 1024
   clocks apart, and there are no errors and no faults. So the net is right
   when data keeps up.
2. Real bench (`kit/run_handin.py ... --trace`), messages of 1, 3 and 6
   frames. The host rule is OK (32/36, 96/100 and 192/196 words) and all
   10 frames decode with correct data. But each frame has 28 stretched
   periods (up to 380 clocks), and frames are ~8160 clocks apart. This is
   the expected failure: 32 bytes per frame minus the 4 pre-loaded. The
   judge will fail the timing on every message.

## Manual: hard, missing or unclear

- Section 9.5 / the bench docstring give the host access cost, but the manual
  never says what data rate a host can sustain into the FIFOs. It is the
  limit that decides whether a fast protocol fits; one line ("at most one byte
  per ~128 clocks") would save working it out.
- Section 3.5 / 4 rule 3: "the pad shows the new level during the clock after
  edge k". My first net was one bit late, because I set SD after the rise
  that should sample it. That was my mistake, not the manual's. But a
  worked example of "data valid before the sampling edge" for a master
  transmitter would help.
- Section 7.2: there is no "FIFO not empty" or "FIFO count" guard. `load`
  enablement is the only way to test that data is present, so the start
  condition is "shift registers D0 and D3 loaded".
- Decided unsure:
  - On underrun I stretch the clock high, so the data stays right and the
    timing breaks, instead of sending wrong bits.
  - Between messages, SD is driven low after the last rise.
  - The lead-in bit (FS high, no slot data) is sent before every restarted
    stream. I read TASK.md's "frame sync is high at the rising edge just
    before the one that samples slot 1's MSB" as needing it.
