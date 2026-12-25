# FlexRay on PetriChip (feat-safe): NOTES

## Claimed grade: **does not fit**

The reasons, in order of how hard they are:

1. **Speed.** At 10 Mbit/s a FlexRay byte (BSS + 8 bits) takes 10 bits x 5 clocks
   = **50 clocks** on the wire, and a frame cannot stall. The host feeds bytes
   over SPI at clk/8. That is 16 SCK periods = 128 clocks per word in a burst,
   and about 200 clocks per single write: measured 204 clocks per push on the
   bench (`demo_coder.py`, part B). So the host is 2.5 to 4 times too slow.
   On-chip buffering is at most 4 TX FIFOs x 4 bytes plus 4 shift registers
   = 20 bytes, and there is no packet memory (manual 7.2, 13). A frame has
   len(data) + 8 wire bytes, up to 262. Measured: even a frame with no data
   (8 wire bytes) sent from one channel breaks off after the 5 buffered bytes
   (part B decodes `[56, 5, 1, 154, 3]` instead of 8 bytes).
2. **The chip lacks CRC, that is XOR, arithmetic** (manual 13: "No arithmetic,
   no comparisons between counters, no checksums"). TASK.md forbids checksums
   on the host. The frame CRC is a 24-bit LFSR with 15 feedback taps
   (0x5D6DCB). The header CRC is an 11-bit LFSR with 5 taps (0x385).
   - I sketched a header-CRC engine: an 11-place Galois register, f tokens
     fanned out to the 4 inner taps, and the wire bit read back through a
     mirror on pin 0. Each XOR tap needs 3 rows (1^0, 0^1, 1^1), each plain
     stage 1 row, plus the f rows. That is about 27 rows and about 19 places
     for the header CRC alone. With the coder (15 rows, 12 places) it comes to
     about 42+ rows of 40 before any multi-channel buffering.
   - The frame CRC would need 15 XOR taps, so it is out of reach in 40 rows
     and 32 places.
3. **Host-word budget.** Even with "host help" (the host computes both CRCs),
   a frame needs reserved bit + 4 indicators + id + length + header CRC +
   cycle + data + frame CRC = 63 + 8L bits from the host. That is L + 8
   words, against the limit of ceil((8L+22)/8) + 4 = L + 7. The net also has
   to be told where the frame ends, which costs one more word. So even
   "pass with host help" breaks the host rule.

So `handin.py` does not try to send frames. setup() starts the pins high and
loads the coder net. send() and finish() write nothing (0 host words). TxD
(pin 8) stays HIGH, the idle level, for the whole run. I judged this better
than putting frames on the wire that break off or carry wrong CRCs, which
would not follow the protocol.

## The net: `flexray_coder.pn`

The net does the coding of ch. 3 on complete wire bytes: TSS (5 bits), FSS,
BSS before every byte, the bytes MSB first, FES, and the DTS for dynamic
frames (1 bit LOW, then 1 bit HIGH). After the FES or DTS it waits 12 or more
idle bits before the next frame can start. D0 carries the wire bytes. D1
carries a control byte whose arrival starts a frame (bit 7 = dynamic). The
end of the frame is "D0 empty" at a byte boundary, so the frame must be fully
buffered.

| Resource | Used (feat-safe has) |
|---|---|
| places | 12 (32) |
| rows | 15 (40) |
| delayed rows | 12 (24) |
| counters | 1 (8) |
| channels | 2 (4) |
| pins | 8 = TxD (uo_out[0]) |

**pncheck** (`check_text(text, PRESETS["feat-safe"])`) reports 33 states, 0
dead markings and 6 pin waits. Every check PASSes: 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock
freedom, and home {fr.IDLE}.

## How I checked the waveform

- `fr_tools.py` has the two CRCs as TASK.md gives them (MSB first, init
  0x01A and 0xFEDCBA, no inversion), the frame layout, and a decoder of the
  pin-8 trace written from TASK.md. The decoder finds the TSS falling edge and
  samples every bit in its middle on the 5-clock grid from that edge. It
  checks TSS 3..15, FSS, BSS/FES, the bytes, DTS 1..60 plus its HIGH bit,
  11 or more idle bits before each TSS, and that every edge in a frame falls
  exactly on n x 5 clocks.
- `demo_coder.py` part A: the net on the bare model with an ideal host. It
  writes the host-computed wire bytes into D0 the clock after there is room,
  which no SPI host can do. 8 frames, static and dynamic, with data from 0
  to 254 bytes, all decode exactly. TSS is 5 bits, DTS 1 bit, idle 13.2 bits
  between frames, and there are no faults. This shows the coding part of the
  net is right and that the limit is the feed, not the net's timing.
- Part B: the same net behind the real SPI bench. The frame underruns, as
  described above.
- `kit/run_handin.py flexray ... --preset feat-safe --trace`: 0 host writes
  in every send() and in finish(), and "host rule: OK". Pin 8 is high from
  clock 0 to the end. Pins 9-14 go low when load() writes PIN_OUT, because
  they are not declared in the net; TASK.md names only pin 8.

## The manual: what was hard, missing or unclear

- §9.5 and §7.2 never give the host's byte rate as a number next to the
  FIFO depth. "About 200 clocks per access" appears only in the session
  brief and the bench docstring. A line such as "a burst feeds one FIFO byte
  per 128 clocks" next to "Only 4 bytes are buffered each way" (7.2) would
  make speed limits obvious at once.
- §13 says "no checksums". It would help to say plainly that CRCs must come
  from the host, or would need an LFSR built from places at about 3 rows per
  feedback tap.
- §3.1/§3.5: the rule that a row's data guard and data action must name one
  channel (8.3, "All channel names in one row must be the same channel")
  means a row cannot test D1 and load D0. I split this into the CTL step.
- What I decided without being sure:
  - The idle time is counted from the end of the FES HIGH bit (static
    frames) or the DTS HIGH bit (dynamic frames), as TASK.md words it. The
    net leaves 12 or more bits.
  - I chose TSS = 5 bits.
  - I read "does not fit" as the right grade, rather than an always-wrong
    partial, because no message can be sent correctly within the host rule.
