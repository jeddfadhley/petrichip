# AM230x sensor on PetriChip (feat-safe, 50 MHz)

## Claimed grade

**pass with host help.** The host computes exactly one thing: it turns the
signed temperature `t` into the AM2302 16-bit field (sign bit 15, magnitude
`abs(t)` in bits 14..0) before splitting it into two bytes. Nothing else is
host work. All signalling, every bit and its timing, the response, the end low
and the **check byte (sum of the four bytes) are made by the net**. The host
words are the four field bytes, written twice (8 words; the limit is 8).

Why the sign conversion stays on the host: done in the net, it needs the sign
before the sum, a "lower bits non-zero" test for every temperature bit on the
wire (bits 14..0 of `-t` are those of `t` inverted above its lowest set bit),
two more bit rows, and a different sum for negative `t`
(`127 - t_hi - t_lo + [t_lo == 0]`, plus a constant-127 counter). My estimate
was 15 to 20 more rows. The net uses 29 of the 40, so that does not fit next
to the check-byte machinery. If the judge counts the sign/magnitude split as
part of "splitting the field into bytes", the grade is **pass**.

## Design

- `am230x.pn`, one net. SDA is engine pin 0 (`uio[0]`), declared `z`. It is
  only ever pulled `low` or `release`d.
- Reply: `IDLE -(SDA fall)-> HL -(SDA rise)-> GO -40us-> low 80us -> release
  80us -> 40 bits -> low 51.5us -> release -> IDLE`. Each bit is low 51.5us,
  then high 26us (0) or 71.5us (1). The rows branch on `TX bit0`/`bit1`. The
  high time ends with the next low, which also does `shift TX, dec n`. When
  `n == 0` at the end of a low, the row that releases the line also does
  `load TX, reload n`. The last row (Ten) needs `TX empty`, `n == 0` and the
  token `CDONE`, the check thread's end.
- Check byte, with no host arithmetic. The host writes the four bytes into the
  reload registers of counters c0..c3 (allowed in `send()`). At the first data
  bit the net reloads them and drains c1, c2 and c3 into c0 with `inc`, so c0
  holds the sum mod 256. c0 is then halved 8 times: the parity is the next bit,
  LSB first, and c1 holds the half, which is moved back into c0. Each bit goes
  into channel CAP (`in SDA lsb bridge`) by a **`shift` taken from the line
  itself**: `when SDA low do shift CAP` shifts in a 0 and `when SDA high do
  shift CAP` shifts in a 1. The reply's own lows and highs give both levels,
  and the guard and the shift read the same synchronised sample. After 8 bits,
  `push CAP` (bridge) puts the byte into TX's FIFO behind the 4 data bytes. A
  read arc on `HIGH` makes the push wait until the first data byte has left the
  FIFO, so it has room. Without that read arc, a message whose sum is 0 pushed
  into a full FIFO (an overrun; found in testing).
- Host: `setup()` only loads the net. `send()` first waits, using free reads,
  until the previous reply is over (`MARK` has IDLE, and TX's TX FIFO is
  empty). It then writes the 4 reloads (one burst, 4 words) and pushes 4
  bytes. `finish()` waits the same way and writes nothing.

## Resources

29 rows of 40: 8 delayed and 21 undelayed (16 in immediate slots, 5 spilled
into timed slots). 21 places, 6 counters (c0-c3, n, nc), 2 channels (0 CAP
bridged into 1 TX), 1 pin (0). Nothing depends on slot priority: every pair of
rows that share an IN place has opposite guards.

## pncheck (`check_text(text, PRESETS["feat-safe"])`)

```
states 581, dead markings 0, pin waits 84
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {IDLE}
```

## How I checked the waveform

`.tmp/myrun.py` runs the hand-in through `kit/blindkit.run` (the judge's
loop and host-word rule). It adds a model of the AM230x host on pin 0 (low
for exactly 50,000 clocks from 500,000 + k·500,000) and a recorder of pin 0.
It then decodes the trace on its own: the 12 host lows must be exactly 1 ms
at the right clocks, so the chip never pulled during them. After each one it
expects exactly 1 response low, 40 bit lows and 1 end low, and no other low.
It measures Tgo, Trel, Treh, TLOW, TH0/TH1 and Ten edge to edge against
TASK.md's limits, and compares the 5 decoded bytes with the bytes I expect
(sign-magnitude t, sum mod 256).

Results: 8 random seeds (mixed sensor range and full field width), a stress
set (sums 0x00/0x55/0xAA/0xFF/0xFE, all-zero data with only short highs, rh
0xFFFF with t ±32767, t = -1), and one seed on `--core plain` (model.py
itself). All ALL OK, with 8 host words per send and 0 in finish. The measured
times are identical in every reply: Tgo 40.0, Trel 80.0, Treh 80.0, TLOW 51.5,
TH0 26.0, TH1 71.5, Ten 51.5 us. Every value is at least 3.5 us inside its
limit. STATUS at the end is 0x4: RUN, no fault, no overrun.

`kit/run_handin.py` has no host model, so no start ever comes and `send #1`
waits until the clock limit. This is expected: message 1 may not overwrite
message 0's reload registers before reply 0. With a 2M-clock limit it shows
`send #0: 8 host writes (limit 8)`.

## Manual: hard, missing, unclear

- §7.3 / §13: "no checksums" is stated, but the trick that made this possible
  is not shown: a channel can be written with arbitrary bits by `shift`ing
  from a line whose level you know (`when PIN low do shift`). The manual could
  say that guard and `shift` see the same synchronised sample. I took that from
  §4 rules 4 and 6 and §5.2, and confirmed it in simulation.
- §7.2 / §9.5: what a `COUNTER` write does in practice is clear (reload
  register). Reloads are a second host-to-net data path with no FIFO. The
  manual does not say this, and I relied on it.
- §7.3: it is not said whether pncheck treats a bridged `push` as an action on
  the partner channel's FIFO. Its PASS covers channel 0's register only.
- §8.6: it is easy to miss that the 17th+ undelayed rows go to timed slots 8+.
  Harmless here.
- `kit/run_handin.py` (not the manual): with no peer device, a protocol whose
  host must wait for the line cannot be run there. I wrote my own host model,
  from TASK.md.
- Decided, unsure: the sign/magnitude split on the host (see the grade).
  Timing targets are the centres of TASK.md's windows; Tgo 40 us (datasheet
  typ. 30). I used no glitch filter on the host start, because the host model
  is clean.
