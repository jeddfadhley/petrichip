# PJDL transmitter (mode 1) on PetriChip, feat-safe

## Claimed grade: pass

The net makes all the signalling: the pads, the sync bits, the data bits (LSB first), the
3-pad frame initializer, the end of the frame and the 520 us idle before each frame.
The host only pushes the message bytes as they are into D0_FIFO: one word per byte, so
`len(msg)` words against a limit of `len(msg)+4`. finish() writes nothing. The host
writes no length and no control word.

How a frame ends: the net checks `D0 empty` at the end of each byte. So the host must
(a) keep the FIFO fed during a frame, and (b) wait to push the next message until the
current frame is over. Both are done with reads only, which are free:
- (a) Before each push it reads STATUS and waits while TX is full. The FIFO is 4 deep and
  one byte leaves every 25,600 clocks, while a push takes about 200 clocks. So the
  FIFO never runs empty in the middle of a frame.
- (b) send() and finish() first wait until D0_CFG says "TX empty" (read first) and then
  MARK shows the token in GAP or READY. A byte only leaves the FIFO inside a frame, so
  this pair of reads means every pushed byte has been sent and its frame has ended.

## Resources
- Places: 6 (GAP*, READY, PADH, SYNCL, BITS, DEC)
- Rows: 9, of which 6 are delayed (slots 0-5) and 3 are immediate (slots 24-26)
- Counters: 2. k (index 0, reload 3) counts the extra initializer pads. n (index 1,
  reload 7) counts the data bits.
- Channels: 1 (D0, lsb, used only for TX). Pin 8 is the data line, starting `low`.

## pncheck (check_text, feat-safe)
19 states, 0 dead markings, 2 pin waits. PASS on 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, deadlock freedom, and home {GAP}.

## Timing (50 MHz)
- Pad: 5800 clocks high (PADH -> SYNCL after PAD-1)
- Sync low bit and data bits: 2200 clocks each
- Bit 7 ends with a delayed row of BIT-2 plus one immediate hop (DEC), so the next pad
  starts exactly 9*BIT after the sync falling edge.
- Idle before every frame, including the first: 26,001 clocks (520 us) from the end of
  the last data bit. The spec minimum is 512 us = 25,600 clocks.

## How I checked the waveform
I wrote my own decoder/checker from TASK.md (`.tmp/check.py`, a scratch file outside
the hand-in). It finds each frame and checks:
- the first pad's width from its rising edge
- 3 initializer pads, each rise and fall at +44 us / +160 us from the previous sync fall
- each byte: the sync low bit, then 8 bits sampled mid-bit (LSB first), with every edge
  at k*2200 from the sync fall, and the next pad's fall at +512 us
- the end of the frame, and the idle of at least 512 us before every frame
- that the decoded bytes equal the messages

Runs, all through kit/run_handin.py with the host rule reported OK:
- 10 mixed messages (lengths 1 to 255, including 0xFF and 0x00 runs, 0x01/0x80
  boundaries): decoded exactly, with 0 timing errors even at zero tolerance (every edge
  exactly nominal)
- 8 messages of 255 bytes (the worst case): exact, 52,674,956 clocks in total, under the
  54,000,000 limit. Note that the runner's default `--max` is 50M, so I used
  `--max 54000000`.
- 3 messages on `--core plain` (model.py itself): the same exact result

## Unclear or decided
- Frame end. I used `D0 empty` plus a host that waits with reads, rather than passing
  the length through a COUNTER reload register. That keeps the host to only the
  message's bytes. Manual 7.2 warns that `empty` cannot tell the end of a message from a
  late host. Here the host is never late, because the bench host is synchronous with
  the clock and has more than 3 byte-times of slack. If the final judge's host could
  stall for more than about 75,000 clocks in the middle of a message, the frame would
  split. I judged that this cannot happen on this bench.
- Idle margin: I chose 520 us, which gives 1.6% margin over 512 us.
- TASK.md says "the first pad from its own rising edge". I took this to mean that the
  first pad of a frame is timed from its rise, and every other edge from the latest
  sync fall. My net is exact either way.
- Manual: section 3.2 / 10.2 (the hop arithmetic) was clear. Section 9.5 does not say
  what the place bit order in MARK is for named nets. I took it from
  `a.symbols["places"]`, the declaration order, which section 8.2 states. The fact that
  the `kit/run_handin.py` default `--max` (50M) differs from TASK.md's 54M limit is not
  explained anywhere.
