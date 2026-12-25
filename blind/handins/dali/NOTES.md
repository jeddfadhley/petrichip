# DALI forward-frame transmitter: notes

## Grade claimed: pass

The net makes every bit and every timing. The host only pushes the two bytes
of each message, `address` then `data`, into D0's TX FIFO: 2 host words for each
message (the limit is 6). `finish()` writes nothing. It only reads (D0_CFG TX-empty and
MARK) until the net is back in `IDLE` after the last frame's settling gap.
`setup()` calls `bench.reset(start_high=True)` and then `bench.load()`, so pin 8
is high from clock 0 and stays high.

## Resources (feat-safe)

- Places: 9 of 32 (INIT, GAP, IDLE, SB, A1, B1, L, A2, B2)
- Rows: 15 of 40. 10 are delayed (timed slots 0-9) and 5 are immediate (slots 24-28).
- Counters: 2 of 8. `n` (counter 0, reload 8) counts the bits of a byte. `g` (counter 1, reload 11)
  counts the passes of the gap loop.
- Channels: 1 of 4. D0, `msb`. No input is used.
- Pins: pin 8 (uo_out[0]) only, declared `high`.

## How the net works

- Half-bit H = 20833 clocks, which is 416.66 us at 50 MHz.
- Start bit: `IDLE -> SB` loads the address byte and drives the line low. `SB -> A1` drives it high H later.
- Each bit has two rows. From `A1`, a branch on `D0 bit1`/`bit0` (`after H-1`) drives the first half,
  which is the inverse of the bit. `B1 -> A1` (`after H-1`) drives `LINE data D0, shift D0, dec n` for the
  second half.
- After 8 bits, `A1 -> L` (`after H-2`) loads the data byte one clock early. An immediate branch in
  `L` then drives the first half at exactly H, because `load` + `data` in one row would
  send the old bit (manual 3.5). The data byte uses A2/B2 in the same way.
- `A2 -> GAP` drives the line high (the stop condition) and reloads `g`. `GAP -> GAP after 65535`
  repeats 11 times, which is 14.42 ms of idle, then `GAP -> IDLE`. At start, `INIT -> GAP` gives the
  same 14.4 ms before the first frame.

## pncheck (check_text, PRESETS["feat-safe"])

49 states, 0 dead markings, 18 pin waits. 1-safety, pin-driver exclusion,
counter-action exclusion, channel-action exclusion, deadlock freedom: PASS.
Home `{IDLE}`: PASS (declared with `home {IDLE}`). Without that line, home
fails only because `INIT` is a one-time start place.

## How I checked the waveform

I wrote `check_dali.py`, a decoder built only from TASK.md. It splits pin 8 into level runs.
A high run longer than 1 ms ends a frame. Each level must be 400.0-433.3 us or 800.0-866.7 us,
and a low level may not be longer than 866.7 us. It decodes the bi-phase halves into bits and requires 17 bits
with a start bit of 1. It checks idle of at least 2.4 ms before the first frame and at least 13.5 ms between
frames, and compares the decoded bytes with the messages. `mkmsgs.py` makes the
message files. I ran `kit/run_handin.py` with `--trace` on 6 sets of 12 messages
(including 0/0, 255/255, 0xAA/0x55, 254/128 and random ones) and on 1 message. Every run gives OK and
the host rule is OK. Levels are 416.66 us or 833.32 us. The first start bit comes 15.4 ms after
clock 0. The gap between frames is about 14.4 ms or more. A run of 12 messages takes 17.9 M clocks (limit 50 M).
After the last edge there are 14.4 ms of idle, plus the runner's tail. The `--core plain` run (model.py)
gave a trace identical to the C core. To test the checker itself, I moved one edge by 40 us
and it was flagged. A wrong message list was flagged too.

## Hard, missing or unclear in the manual

- Section 13 says the longest delay is 65,536 clocks. Section 1 says DELAY is 0-65,535. Both
  agree that `after 65535` gives a period of 65,536. I used that, and the model confirms it.
- Section 5.3 and the bench say load() writes PIN_OUT. My net declares only pin 8 high,
  so pins 9-14 fall to low at load time (clock ~49,000). TASK.md only checks pin 8, so I left it.
- Section 7.2 says `CH empty` cannot mark the end of a message. I made each frame take exactly 2
  bytes, so the framing is fixed by the byte count. If the host were late with the data byte,
  the line would be stretched. That cannot happen here, because `bench.send` pushes both bytes back to
  back, about 400 clocks apart, and the data byte is needed 8 bits (~6.7 ms) later.
- Decided: settling gap 14.4 ms (> 13.5 ms with margin). The stop/idle after the last frame
  is made by `finish()` waiting for the net to return to IDLE (≥ 14.4 ms).
- Decided: the trailing high half of a final 1-bit merges into the stop condition. The last
  edge is then the mid-bit rising edge, which is normal for DALI.
