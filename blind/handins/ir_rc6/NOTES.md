# ir_rc6: Philips RC-6 mode 0 transmitter, notes

## Claimed grade: **pass**

The host only passes the message's fields: per message it pushes `address` and
`command` into channel 1 and `toggle` (0 or 1) into channel 0. That is 3 host
words per message (limit 7), and 0 in `finish()`. All the bit coding, header
bits, trailer, timing and frame spacing come from the net (`rc6.pn`).

## Resources (feat-safe)

- Places: 17 of 32 (IDLE LEAD SP S1 S2 M1-M5 TR TR2 FIRST B1 B2 X GAP)
- Rows: 20 of 40. 17 delayed rows (timed slots 0-16 of 24), 3 immediate (slots 24-26)
- Counters: 3 (c: leader loop, n: bits per byte, g: silence loop)
- Channels: 2 (ch 0 `DT` lsb: toggle; ch 1 `DA` msb: address, command)
- Pins: pin 8 (uo_out[0]) only, declared `low`

## How it works

- t = 22222 clocks (22222.2 rounded; error 0.001%).
- `IDLE -> LEAD` fires when the toggle byte is in channel 0. The host pushes it
  last, after address and command. It loads the toggle and raises the pin.
- Leader 6t is too long for one DELAY (max 65,535), so it is a counter loop of
  2t steps. The fixed start bit and mode bits 000 are one row per level change.
- Trailer: `IR data DT` (the toggle bit) at 16t, `IR toggle` at 18t. The
  address byte is loaded at the same time.
- Data bits: `B1 -> B2` (mid-bit) toggles the pin and shifts. `B2 -> B1` (bit
  boundary) drives the new end bit. After the address byte, `B2 FIRST -> X`
  loads the command `after T-2` and `X -> B1` sends its first bit one hop later
  (manual 3.5: `load` and `data` in one row sends the old bit). Equal halves
  join on their own because the level does not change.
- At 52t `B2 -> GAP` drives the line low. The `GAP` loop (94 x 2t) keeps it
  idle until 240t after the frame started, then the net goes back to `IDLE`.
  So frames start exactly 240t apart (later if the host is late), and the
  silence after each frame is 188t.
- send() waits (free reads) until channel 0's TX FIFO is empty, which means the
  previous frame has started. So channel 1 never holds more than 4 bytes.
  finish() waits until the last toggle byte is taken and `GAP` is marked (the
  last bit is on the wire).

## pncheck (check_text, feat-safe)

states 142, dead markings 0, pin waits 3. PASS: 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock
freedom, and home-state reachability (home {IDLE}).

## How I checked the waveform

`kit/run_handin.py ir_rc6 MSGS.json --trace` on the default C core with 12
messages: (0,12,1) twice, (255,255,0), (0,0,0), (0xAA,0x55,1), (1,128,0) and 6
random ones. I also ran 2 messages on `--core plain`. I wrote my own decoder,
`decode.py`, from the TASK.md rules. It splits the pin-8 trace into marks and
spaces and checks that each is a whole number of t within ±10%. It expands
them into half-bits and checks leader 6t/2t, start bit 1, mode 000, a trailer
with 2t halves, and bi-phase on every bit. It checks that the decoded
address/command/toggle equal the messages, in order and one frame per message,
that the silence after each frame is at least 0.9·6t, and that frames start at
least 0.9·240t apart. Result: ALL OK. The worst deviation was 0.001%, frames
were 240.00t apart, and the host rule was OK (3 writes per send). I also read
one raw mark/space list by hand (M6 S2 M1 S2 M1 S1 M1 S1 M3 S2 ... for
toggle=1).

Note: 12 messages at 240t each take about 60M clocks, which is more than the
runner's default `--max` of 50M. I used `--max 80000000`. 240t per frame is
what the protocol requires, so I assume the judge's MAX_CLOCKS allows for it.

## Hard, missing or unclear in the manual / decisions

- Section 13 / 8.4: the DELAY limit (65,535 clocks, about 2.9t here) means
  every wait over 2t needs a counter loop. That is clear, but section 13 says
  "at most 65,536 clocks", while sections 1 and 8.4 say DELAY is 0-65,535 (so
  the wait is 65,536 clocks). The two are consistent once you read it twice.
- Section 9.5: it was not obvious how to read one place from the host. I used
  the assembler symbol `rc6.GAP` and MARK at 0x03/0x04.
- Decided: the frame period is exactly the nominal 240t, not less (the -10%
  tolerance is the judge's margin, not mine). The toggle is sent as the given
  0/1 byte, and the net uses only bit 0 of it.
- Decided: the last half of a frame that ends in a 1 bit is a space, so it
  merges with the idle line. This is normal for RC-6, so the frame then looks
  51t long on the wire.
- Unsure: whether the judge's clock budget (MAX_CLOCKS) covers 240t per
  message. I can't control it without breaking the repetition rule.
