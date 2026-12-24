# Tolerance: what the standards ask and what each net should stand

Written and committed before any sweep was run. Nothing below was changed afterwards; corrections are in `notes/TOLERANCE.md`.

One clock is 20 ns. Real edge times are fractions of a clock; the chip sees an edge at the next whole clock. `x` is the real time of an edge, `f` the first clock that sees it, so `0 <= f - x < 1`. Constants are the ones in the net files: B = 434, GAP = 16,709, Q = 125, TO = 50,000 (i2c_timeout), TO = 1000 (referee), S = 8.

**Errors.** Any wrong, lost, extra or wrongly framed byte; for the referee, an alarm on a legal transfer or none on a NACKed one.

**Disturbances.** *Clock error*: the sender's bit time is `B(1+e)`; positive e is a slow sender. *Jitter J*: every edge moves by +J or -J, each with probability 1/2 (the worst case for a given J). *Glitch g*: one pulse of g clocks, inverted, at one uniformly random clock per message, on one random input. *Skew d*: one wire moved against the other. *Slow edge W*: after every edge the input reads random levels for W clocks. A clean slow edge is only a delay. This model is harsher than a pad with hysteresis. For I2C and GPIB the disturbance is at the chip's input; the partner sees the true wire.

## Left out

- **I2C device net**: none exists in `nets/`. The I2C nets here are controllers and a listener.
- **SPI controller, 1-Wire, i2c_ctrl_rw**: they read a pin at times they choose themselves; not in this list.
- **Clock error for I2C and GPIB**: the partner has no clock of its own. What it can vary is how late it answers and how long it stretches, so those are swept.

## uart_rx (8N1, 115,200 baud)

Asked. ITU-T V.14 (03/93) section 3: sender rate +1% to -2.5% (basic), +2.3% to -2.5% (extended). ITU-T V.28 (03/93) section 5: transition within 3% of a bit (13 clocks) and with no reversal. No standard asks for glitch rejection or gives a jitter figure for this link.

| Sweep | Working | Last good | First bad |
|---|---|---|---|
| slow sender | stop bit sampled at f + 9.5B + 1, must be after x + 9B(1+e) | +5.55% | +5.60% |
| fast sender, frames back to back | same sample before x + 10B(1+e) | -4.95% | -5.00% |
| fast sender, idle between frames | last data bit at f + 8.5B before x + 9B(1+e) | -5.50% | -5.55% |
| jitter, back to back | 2J + 2 <= B/2 | 107 | 108 |
| glitch | one sample per bit, no vote: 9 sample clocks, plus about 3 around the middle of the start bit, in 4340 | none | 1 clock, about 0.28% of frames |
| slow edge | the start edge is taken as late as x + W; W + B/2 + 1 < B | 215 | 216 |

## modbus_rx (8N2, 115,200 baud, GAP = 3.5 characters)

Asked. MODBUS over Serial Line V1.02: section 3.2, accept 2% rate error in reception; section 2.5.1.1, frames separated by at least 3.5 characters, and above 19,200 baud fixed timers are recommended: 750 us inside a frame, 1750 us between frames. TIA-485-A: transition time at most 0.3 of a bit (130 clocks; taken from TI application notes, the standard was not read).

| Sweep | Working | Last good | First bad |
|---|---|---|---|
| slow sender | as uart_rx | +5.55% | +5.60% |
| fast sender | the second stop bit hides the early stop sample | -5.50% | -5.55% |
| silence of exactly 3.5 characters of the sender's clock | the net needs 49.5B + 2 clocks from start edge to start edge; the sender gives 49.5B(1+e) | +0.015% and slower | 0% and every fast sender: frames joined |
| pause of 750 us inside a frame | 37,500 > GAP = 16,709 | none with the file's GAP | splits every frame; clean with GAP = 87,500 |
| jitter | 2J <= B/2 | 108 | 109 |
| glitch | as uart_rx, and a glitch late in a gap restarts the gap count | none | 1 clock |
| slow edge | W + B/2 < B | 216 | 217 |

## spi_dev (mode 0)

Asked. SPI has no standard. The net's own claim: controller half period of at least 6 clocks.

| Sweep | Working | Last good | First bad |
|---|---|---|---|
| SCK half period h, both ways | the byte boundary takes 5 clocks: synchroniser 2, push, load, drive | 5.00 | 4.75 |
| h, received bytes only | WR must be marked before the next rise | 3.00 | 2.75 |
| slow SCK | no timed rows | no limit | |
| jitter on every edge, h = 8 | 8 - 2J >= 5 | 1.50 | 1.75 |
| MOSI late against SCK, h = 8 | same clock as the rise still works | 8.00 | 8.25 |
| MOSI early, h = 8 | needs one clock of hold | 7.00 | 7.25 |
| glitch | SCK edges are not filtered | none | 1 clock |
| slow edge | two samples in one edge can make an extra SCK edge | 1.00 | 1.25 |

## i2c_ctrl with a stretching device (Q = 125, 100 kHz)

Asked. UM10204 rev. 7 table 11, Standard-mode: device answers within tVD;ACK = 3.45 us (172 clocks); rise up to 1000 ns (50 clocks), fall up to 300 ns (15); stretching has no limit (3.1.9); spike filter not required in Standard-mode (table 10). The controller's own output: tLOW >= 4.7 us, tHIGH >= 4.0, tHD;STA >= 4.0, tSU;STO >= 4.0, tBUF >= 4.7.

| Sweep | Working | Last good | First bad |
|---|---|---|---|
| stretch length | the high-time row starts counting when SCL is high | no limit | |
| device ACK, clocks after SCL falls, no stretch | the NACK row needs 2Q clocks of SCL and SDA high; first possible at 4Q | 499 | 500 |
| ACK later than the device's own SCL release | same row | 249 | 250 |
| glitch | every row that reads the bus needs 2Q clocks in a row | 249 | 250 |
| slow edge | a random level cannot hold for 250 clocks | no limit (try to 500) | |
| own output | low 250, high 252, START hold 250, STOP set-up 252 clocks | meets the table | |

## i2c_timeout (as i2c_ctrl, TO = 1 ms)

Asked. As above. UM10204 has no stretch limit; SMBus allows a device 25 ms.

As i2c_ctrl, except stretching: last good 49,997 clocks after the controller releases SCL, first bad 49,998. So the file's TO refuses stretching that both documents allow.

## demos/i2c_referee (Q = 32.5: tLOW 1.3 us, 385 kHz)

Asked. UM10204 rev. 7, Fast-mode: SCL from 0 to 400 kHz; inputs suppress spikes up to 50 ns (2.5 clocks); rise and fall up to 300 ns (15 clocks); SDA may change as soon as SCL is low (tHD;DAT = 0).

| Sweep | Working | Last good | First bad |
|---|---|---|---|
| fast bus, quarter period | the R/W bit needs two samples of SCL high | 1.00 (12.5 MHz) | 0.95 |
| slow bus, quarter period | SCL low for TO = 1000 clocks is a timeout | 499.5 (25.03 kHz) | 500 |
| jitter | 2J <= Q | 16.25 | 16.50 |
| SDA early or late against SCL | SDA may share a clock with an SCL edge but not cross it: no guard time | 32.50 | 32.75 |
| glitch | edges are taken from single samples | none | 1 clock (20 ns): short of the 50 ns filter |
| slow edge | as spi_dev | 1.00 | 1.25 (25 ns): short of 300 ns if the pad does not clean the edge |

## demos/gpib_talker (S = 8)

Asked. IEEE 488.1 timing table (as reprinted in Intel's MCS-48 manual): T1, data settled before DAV, at least 2 us; 1100 ns with three-state drivers, 350 ns at the very least. The net drives DIO open-drain, so 2 us = 100 clocks. The handshake itself has no time limits.

| Sweep | Working | Last good | First bad |
|---|---|---|---|
| T1 | DAV falls S clocks after DIO8 | 8 clocks = 160 ns: short of 2 us | |
| listener speed and jitter | interlocked | no limit | |
| NDAC later than NRFD | the talker waits for NDAC high, then low | no limit | |
| NRFD later than NDAC (listeners 0-2, 3-25, 40-160 clocks) | a stale "ready" is believed once the lag exceeds one whole cycle of the slowest listener | 98 | soon after 98 |
| glitch | `DAVL -> IDLE when NDAC high` has no filter | none | 1 clock, on NDAC while DAV is low |
| slow edge, three fast listeners | NDAC must still bounce when DAV has fallen: 13 clocks are always safe; above that it needs 8 lucky samples on two wires (2^-16 a clock) | 13 | somewhere from 30 to 100, rare |
