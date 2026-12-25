# f13a QUINTRUN: NOTES

## Claimed grade

**Does not fit.** The reason is rows, and underneath that, arithmetic the chip lacks
(manual section 13: "No arithmetic, no comparisons between counters, no checksums").
A pass needs the net to turn each byte (and the header N) into four base-5 digits,
most significant first, plus the two mod-5 checks c1 and c2, and to send them as timed
runs. Every way I found to do that on PetriChip needs more than the 40 rows (24 timed)
and 32 places of `feat-safe`.

The handed-in net (`idle.pn`) only drives LINE (pin 0) high, its idle level. The
capture is then one high run: a valid idle capture with no messages and no errors. It
does **not** send the messages, so it fails the test. That is the honest result of
"does not fit". `send()` and `finish()` write nothing.

"Pass with host help" does not work either. With the host doing the coding, a block of
six symbols needs at least 18 bits (6 x 3 bits), so at least 3 host words per block
(FIFO and COUNTER writes carry 8 bits each). That is 3(N+1) words per message against a
limit of N+4, which already fails at N = 1. The only 8-bit form of a block is the byte
itself, and then the net has to do the base-5 work.

## Resources used (hand-in net)

1 place (`IDLE`), 1 row (`IDLE -> IDLE`, undelayed), 0 delayed rows, 0 counters,
0 channels, 1 pin (LINE = pin 0, `high`).

## pncheck (check_text, PRESETS["feat-safe"])

states 1, dead markings 0. PASS on 1-safety, pin-driver exclusion, counter-action
exclusion, channel-action exclusion, deadlock freedom and home state.

## How I checked the waveform

I ran `python3 kit/run_handin.py f13a .tmp/m.json --preset feat-safe --trace .tmp/t.txt`
with the messages [167] and [0,255,3]. The host rule was OK (0 words per send). The
trace has a single entry, `0 0000ff`: pin 0 is high from clock 0 (pull-up, then driven
high by the load) to the end. By the receiver procedure that is one high run: no frames
and no errors. No messages are produced.

## Why it does not fit (designs I counted)

The protocol needs these parts. All are counted on `feat-safe`.

1. **Emitter and framing.** A run of 40 + 30*s comes from a timed unit loop plus a
   timed end row. A ring emitter of 5 places costs 5 timed rows, a counter emitter 2
   timed rows per source counter. On top of that come START (250 low), the gap
   (>= 400), the header-then-N-blocks count, and loading the byte: about 6 to 8 rows.
2. **Base-5 conversion.** The fastest form is a bit-serial long division by 5: a
   5-place remainder ring with 10 rows (state x end bit), driving the quotient bit on a
   scratch pin and shifting it back into the same channel (the 3-edge read-back is
   absorbed with 3 flush shifts). One pass costs about 11 clocks, plus about 4 rows of
   pass control and ring reset. It gives the digits **least significant first**
   (d4, d3, d2, then d1 = the last quotient), but they must be sent d1 first. So either:
   - **store** three digits. Moving a ring into a counter costs 4 rows per target
     counter, so 12 rows. There are also not enough counters left once the checks and
     the frame count are added. Unary codes in a FIFO byte through a bridged pair
     reverse only within one byte, and d3 + d4 need up to 10 bits. Or:
   - **recompute** each digit from a copy of the byte (bridge push): 4+3+2+1 passes per
     block, with per-position pass counts that need extra places and rows. Also, d1's 4
     passes (about 50 clocks) do not fit inside the 40-clock run before it, unless there
     is an output buffer and a second writer/reader pair.

   The unary alternatives (byte to counter by Horner doubling, about 9 rows, then
   division with a ring and a quotient counter, 6 rows per pass, plus transfers) take
   more rows. They are also too slow: about 1.25*v clocks against a 240-clock minimum
   block.
3. **Checks.** c1 = -sum(d) and c2 = -sum(i*d_i) mod 5. The cheapest I found is two
   5-place rings, rotated in step with the emitter's unit loop (gated by a read arc on
   the unit phase), and kept rotating during the c1 and c2 runs until they reach 0. That
   costs 5 timed rows each. But c2's weight i per unit needs a rotation by i per unit
   (about 20 rows), or a prefix-sum trick (c2 = A1+A2+A3+A4, the running sums), which
   needs a ring-to-ring add after each digit (about 25 rows).

The best total I could reach was about 45 to 55 rows, and 25 to 30 places counting the
control places. That is over the 40 rows. Several versions also went over the 24 timed
rows or the 8 counters. I stopped there rather than hand in a net that sends wrong
frames: a wrong frame is a decoder error, which is worse than an idle line.

## Hard, missing or unclear in the manual

- Section 13 says there is no arithmetic. For this protocol that is the whole problem.
  A worked example of a mod-k accumulator, or of bit-serial division using a pin
  read-back into `shift`, would help; I worked out the 3-edge loop from sections 4 (rules
  6-7) and 5.2.
- Section 7.3 (bridge): it is clear that a push copies the register without changing it,
  so one byte can be copied several times. It does not say directly whether a bridged
  channel's own TX FIFO can still be written by the host, or what happens if both write
  at once (only "a host write ... at the same edge as a bridged push is dropped").
- Section 9.5 / the bench docstring: host accesses are about 200 clocks each, while a
  QUINTRUN block can be as short as 240 clocks. Feeding the FIFO in step needs care, and
  the manual gives no burst timing for `D<k>_FIFO` streams (the bench shows about 128
  clocks per extra word).
- The heredoc and temp-file limits of this sandbox are not part of the manual. I noted
  them only because they cost time.

## Decisions taken while unsure

- I read "does not fit" as allowed to come with a net that keeps the line idle (one high
  run, no errors), rather than an empty folder. The capture starts high (pull-up on
  pin 0 and `pin LINE = 0 high`), so it is valid but holds no messages.
- I did not use `bench.reset(start_high=True)`. Pin 0 is a uio pad with a pull-up, so it
  is high without it.
