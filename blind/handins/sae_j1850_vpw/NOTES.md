# SAE J1850 VPW transmitter: notes

## Claimed grade

**Pass with host help.** The only thing the host computes is the message
length: `len(msg)`, written into counter `nb`'s reload register (one host word
per message). Everything else is done by the net: SOF, every symbol and its
timing, the alternating passive/active symbols, CRC-8 (computed bit by bit in
the net), CRC inversion, EOF and IFS. The host passes the bytes as given into
D0's TX FIFO, one word per byte. So send() uses len(msg)+1 words (the limit is
len(msg)+4), and finish() uses 0.

The host also waits (reads only) at the start of each send() until the
previous frame is fully out (place `IDLE` is marked and D0's TX FIFO is empty).
finish() waits the same way, then runs 15,500 clocks so the recording has a
full EOF (Tv5) before the judge's tail starts.

## Resources (feat-safe)

| Item | Used | Limit |
|---|---|---|
| Places | 22 | 32 |
| Rows | 32 | 40 |
| Delayed rows (`after N`, N >= 1) | 12 | 24 timed slots |
| Undelayed rows | 20 (16 in immediate slots, 4 spill into timed slots 12-15) | |
| Counters | 6 (nb, k, kz, ka, kb, kc) | 8 |
| Channels | 2: D0 (ch 0, msb), C (ch 1, msb, input pin 0, bridge) | 4 |
| Pins | pin 8 = bus (uo_out[0]); pin 0 = uio[0], an internal read-back pin for the CRC | |

None of the rows depends on priority: every pair of rows that shares an IN
place has opposite guards (counter == 0 / != 0, bit0 / bit1, `not LAST`). So
the 4 spilled rows cause no problem.

## How the net works (j1850.pn)

- **Frame start.** `IDLE -> CL after TIFS-1 do load D0, BUS high, ...` is
  enabled only while D0 holds a byte, so SOF comes at least 302 µs after the
  host's first byte, and the host only pushes that byte once the previous frame
  has ended. The same row reloads `nb` from the host's length.
- **SOF.** It lasts exactly 10,000 clocks. During SOF, C is cleared with 8
  shifts while pin 0 is low.
- **Symbols.** The two bits of a pair (passive, then active) are handled by
  two branch rows each, which test D0's end bit. The first bit of each byte is
  passive because each byte has 8 bits. Delayed rows are set to `TS-3` /
  `TL-3`, so with the three hops each symbol on the normal path is exactly
  3,200 or 6,400 clocks. On the byte-end paths, the CRC-byte path and the last
  symbol, a symbol is 1 or 2 clocks longer or 1 clock shorter (at most 40 ns).
- **Byte end.** If `nb != 0`, the net loads the next host byte. If `nb == 0`,
  `push C` puts the CRC register into D0's TX FIFO through the bridge (ch 1 ->
  ch 0), and the net sends that byte through the same symbol rows, marked
  `LAST`. After its 8th symbol the line goes passive and the token returns to
  `IDLE`.
- **CRC in the net.** Channel C holds d = ~crc (preset 0x00, so it ends as the
  inverted CRC that goes on the wire). C's input pin is pin 0, which the net
  drives itself. "Drive pin 0, then shift C at least 3 clocks later" turns
  C plus the pin into a 9-bit ring. For each message bit b, the start-of-symbol
  row passes b to the CRC engine (place B0/B1). Then f = crc7 ^ b, which means
  f = 1 exactly when d7 == b.
  - f = 0: drive the pin to 1, rotate once. This gives d<<1 | 1.
  - f = 1: drive the pin to 0, rotate 10 times (period 4 clocks): rotations
    1-4 plain, 5-7 inverted, 8-10 plain. This gives (d<<1 | 1) ^ 0x1D.
  
  The engine finishes in about 50 clocks, long before the 3,200-clock symbol
  ends. A join (`PE CD`, `AE CD`) makes the symbol wait for it anyway. While
  the CRC byte itself is sent, the engine runs on garbage. That does no harm,
  because C is cleared at the next SOF.

## pncheck (check_text, feat-safe)

```
states 103069, dead markings 0, pin waits 12593
PASS 1-safety, PASS pin-driver exclusion, PASS counter-action exclusion,
PASS channel-action exclusion, PASS deadlock freedom,
PASS home-state reachability: home {IDLE}
```

## How I checked the waveform

I wrote my own decoder, `.tmp/check.py`, from TASK.md. It reads the
`run_handin.py --trace` file and takes the bus as pin 8. It checks:

- idle of at least 298 µs from reset to the first SOF, and between frames
- SOF between 198 and 202 µs
- every symbol inside a frame is short (62-66 µs) or long (126-130 µs), with
  the bit taken from the level and the length
- the bit count is a multiple of 8
- the bytes equal the message plus the CRC (CRC-8 0x1D, preset 0xFF,
  inverted; it checks "123456789" -> 0x4B)
- one frame per message
- EOF of at least 278 µs to the end of the recording

Results:

- 16 messages (the TASK example, all-zero, 11 x 0xFF, random): all OK.
- 30 random messages of 4 to 11 bytes, biased toward 0x00 and 0xFF: all OK.
  Symbols measured 63.98-64.04 µs and 127.98-128.04 µs, SOF 200.00 µs.
- The plain Python core (`--core plain`) gives a trace byte-identical to the
  fast core on 2 messages.
- Host rule OK in every run.

The 30 messages took 11.4 M clocks, so about 50 maximum-length messages fit in
the 20 M clock limit. That limit is set by the protocol's speed, not by the net.

## Hard, missing or unclear in the manual, and decisions

- **No arithmetic or checksums (section 13).** The CRC had to be built from a
  channel shift register and a read-back pin. The manual does not show this
  pattern. It follows from sections 3.5 (shift fills from the input pin), 4
  rule 7 (read-back latency of 3 edges) and 7.3 (bridge, to move the result
  into the TX channel).
- **Message boundaries (section 7.2).** `CH empty` cannot mark the end of a
  message, and there is no way to move a FIFO byte into a counter. So I let
  the host write the length into a COUNTER reload register, which TASK.md
  allows in send(). I decided this is "passing a field", not protocol work,
  but because I am not sure, I claim "pass with host help".
- **Pin 0 toggles** during the CRC computation. It is an internal pin, not
  the bus. TASK.md defines the bus as pin 8 only, so I decided this is fine.
- **Clearing the shift register.** Section 9.5 says only reset clears shift
  registers. So the net clears C itself at every SOF and does not rely on
  reset.
- **The host's waits.** send() waits for the previous frame to finish before
  it writes the new length, so the reload register is never overwritten while
  a frame is still waiting to start. This costs about 16 µs of extra idle per
  frame. TASK.md sets no upper limit on gaps.
- **Section 8.6 spill rule.** With 20 undelayed rows, 4 of them land in timed
  slots. I made sure that no conflict depends on slot order.
