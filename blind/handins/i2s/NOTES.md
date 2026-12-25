# I2S transmitter (Philips format, clock master) on PetriChip, feat-safe

## Claimed grade: pass

The net produces all of the signalling: SCK, WS, SD, the lead period, word
and frame boundaries, and the stop at the end of each message. The host does
no protocol work. It splits each sample into 4 bytes (32-bit two's
complement, MSB first; left word, then right word) and writes them as **one
burst** to `D0_FIFO`. That is 8 host words per frame, against a budget of
8 per frame + 4. `finish()` writes nothing. Reads (MARK, D0_CFG) are used
only to wait.

## Resources (feat-safe: 32 places, 40 rows, 24 timed, 8 counters, 4 channels)
- Places: 14 (FIRST FW IDLE IW HI LO LB LBW LBR CONT END STOPH SL SR)
- Rows: 16. 10 delayed (slots 0-9) and 6 immediate (slots 24-29).
- Counters: 2. `n` (counter 0, reload 7) counts bits in a byte. `w` (counter 1, reload 3) counts bytes in a word.
- Channels: 1, D0, `msb`.
- Pins: SCK 8, WS 9, SD 10. All start low.

## Timing design
- The SCK period is always 16 clocks (320 ns, 3.125 MHz, +1.7 %), high 8 and low 8.
- SD changes at the SCK falling edge, 8 clocks after a rise. At a word's LSB, WS
  changes one clock later (9 clocks after the rise), because a row has only 2
  pin actions. Nothing changes on a rising clock.
- First message: the first byte is loaded, then after D = 64 clocks there is one
  lead rise with WS low, then the left MSB.
- At each frame end (right word's LSB, WS already low), one immediate row decides
  the next step. If D0 holds a byte, the stream continues. If D0 is empty, the
  last rise happens, SCK falls 8 clocks later and rests low. A later message
  restarts from IDLE. It loads the byte, waits D clocks, puts the MSB on SD,
  and rises 8 clocks later. The edges are 1 + 64 x frames in total.
- **Throughput is the critical point.** A FIFO burst brings in one byte every 128 clocks
  (16 SPI bits x 8 clocks), and the net uses one byte every 128 clocks. The
  rates are equal, so the FIFO level does not drift. The start delay D keeps
  about 1 byte buffered. `send()` first waits, using free reads, until the net
  is at rest (FIRST or IDLE marked, TX FIFO empty). Each message therefore
  starts a fresh, paced stream, and SCK pauses only between messages.
  Measured margin: with D swept over 4..550, a 6 x 8-frame run is correct for
  16 <= D <= 500. D = 64 leaves about 48 clocks before the FIFO runs dry and
  about 3 bytes before it overflows.
  A slower SCK (17 clocks) would drift 1 byte per 17 bytes and overflow the
  4-byte FIFO on 8-frame messages. That is why the period is 16.

## pncheck (check_text, feat-safe)
states 137, dead markings 0, pin waits 10. PASS on: 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock
freedom, and home {IDLE SL} reachable from every state.

## How I checked the waveform
`check_i2s.py` (in this folder) is a decoder I wrote from TASK.md. It
rebuilds every clock from the `run_handin.py --trace` file and checks:
- the number of rising edges is exactly 1 + 64 x frames, and SCK is low at the end;
- every period is 15-17 clocks, and longer gaps come only at message boundaries;
- high and low times are >= 6 clocks;
- no WS/SD change falls on a rise clock;
- every WS/SD change comes <= 11 clocks after the previous rise, or >= 3 clocks
  before the next rise after a pause;
- the lead period has WS low;
- each word decodes MSB-first on the rising edges, with WS correct for bits
  0-30 and showing the next word's level on the LSB.
Messages tested: the TASK.md example, six 8-frame messages back to back, and
random sets of 1-10 messages of 1-8 frames with extremes (-2^31, 2^31-1, 0,
-1, 1, -2). All pass, and the host rule was OK on every run. The `--core
plain` trace is byte-identical to the fast core. Setting D to 4-12 makes the
checker report errors, so the checker does catch a broken stream.

## Hard, missing or unclear in the manual / decisions made
- Section 9.5 / kit docstring: the manual does not give the exact host write
  rate for a FIFO burst. I worked it out from `petribench._xfer`: 72 clocks of
  overhead, then 128 clocks per word. The design depends on this rate, and on
  the RTL host having the same timing. The judge reruns on RTL; I assumed the
  same bench SPI timing there.
- Section 7.2 says `empty` cannot tell the end of a message from a late host. I
  decided not to send a length word. The host is never late, and `send()`
  waits for the net to rest, so empty at a frame end always means the end of
  the message. If a byte were ever late mid-frame, the stream would stall.
  This did not happen in any run, with about 48 clocks to spare.
- A row has only 2 pin actions (section 8.3), so SCK, SD and WS cannot all move
  in one row. I put WS one clock after SD, which is allowed by the <= 11-clock delay.
- The judge's exact rule for "change after a pause" is unclear. I read it as:
  after a pause, the first WS/SD change must be >= 3 clocks before the next rise.
  My net makes that change 8 clocks before.
- I assume one host word per byte is fine even though each word is 16 bits.
  The FIFO takes only the low 8 bits (section 9.5).
