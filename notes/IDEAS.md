# Chip-feature ideas and decisions log (by an AI agent)

23 Dec 2026. For gate G1 (29 Dec). Each candidate has a cost, a risk and a recommendation. Ranking is (appeal x flexibility gain) / (area + risk).

## How the numbers were made

- **Area** is cell area in um2 from yosys with the IHP SG13CMOS5L typical library (the copy `sizing/synth.sh` fetches into `sizing/pdk`). Each candidate is a small stand-alone circuit in `notes/ideas-proto/proto.v`; `notes/ideas-proto/synth.sh` rebuilds `results.txt`. These are IHP cells, so no scaling from generic-cell counts is needed. They are flop-based; storage moved to latches costs about 0.65x.
- **Baseline**, from the area study's runs (notes/AREA.md, on a prototype, not the Hardcaml core): SPEC sizes are 884.7k um2 with flop config, 678.9k with latch config, 639.5k with latch config and lean pins. The 8x4 core is about 1,208k um2, so SPEC sits at 53 to 56% before routing. MID (48 places, 64 rows, 8 counters, 4 channels) is 1,105k: it does not fit.
- **Budget.** `notes/AREA.md` does not exist yet. Until it does, I assume about 40k um2 for features. This is my guess, not a measured routing limit.
- **Verification cost**: S = model change, one Cyclesim test, one formal property (under half a day). M = about a day. L = two days or more.
- Estimates marked "est." are arithmetic, not synthesis.

## Ranked list

| # | Candidate | Area (um2) | Verif. | Risk | Verdict |
|---|---|---|---|---|---|
| 1 | 4 channels + 8 counters, FIFO depth 4 | about +15k | S | low | **YES** |
| 2 | Channel bridge (RX of one channel feeds TX of another) | about +4k | M | low-med | **YES** |
| 3 | First-fault capture register | 1.5k | S | low | **YES** |
| 4 | Breakpoint: halt on place or on row | 4.9k | S | low | **YES** |
| 5 | Counter INC (counted places) | 0.5k | S | low | **YES** |
| 6 | Fairness as a net idiom | 0 | done | none | **YES (net, not RTL)** |
| 7 | Live load while running, as a demo and loader rule | 0 | M | low | YES (no RTL) on 23 Dec, **withdrawn 24 Dec** |
| 8 | Wait timeouts as a documented idiom | 0 | S | none | **YES (no RTL)** |
| 9 | CRC unit per channel | about 13k | L | med | LATER |
| 10 | Counter capture into FIFO (pulse width) | about 1.5k on top of 2 | M | low | LATER |
| 11 | Referee mask (runtime mutex check) | 6.0k for 2, 12.1k for 4 | S | low | LATER |
| 12 | Token recorder | 44.9k (32 entries), 85.9k (64) | M | med | NO |
| 13 | Hardware round-robin | +34.4k | L | high | NO |
| 14 | Weighted arcs, k-bounded places | large | L | high | NO |
| 15 | Row-disable mask | 3.7k | S | low | NO |
| 16 | Open drain per action | 0 | - | - | already in SPEC |

The five RTL YES items total about 26k um2: 2% of the core, 4% of today's cells.

## YES

**1. Four channels and eight counters.** SPEC 2 names this as "the real concurrency limit": with 2 channels only two protocols move data at once. `nets/four.pn` (UART TX + RX, SPI, I2C) already needs 4 channels and 4 counters and is tested that way. Without this the four-at-once demo does not run on the chip.
Cost: one channel with 8-deep FIFOs is 13.0k; with 4-deep FIFOs 7.1k. Four channels at depth 4 cost 28.5k against 26.0k for today's two at depth 8, so the channels are nearly free. Four more counters: 4 x 1.45k = 5.8k. Three more index bits per row: 48 x 3 latches, about 4.5k (est.), plus wider selects, about 2.5k (est.).
Trade: depth 4 gives WS2812 a 40 us refill window instead of 80 us. If there is room, keep depth 8 (+23k).
Verification: a Config change. `STATUS` already holds 4 channels (notes/QUESTIONS-A.md, item 13).

**2. Channel bridge.** One `D_CFG` bit: this channel's `PUSH` writes the partner channel's TX FIFO instead of its own RX FIFO. Then UART-to-SPI, UART-to-I2C and SPI-device-to-UART run with no host traffic at all: one net receives, another sends, and the FIFO between them is a counting place (SPEC 1.2 already treats it so). A PIO-style chip needs a CPU to move each byte. This is the handshake demo the net model is best at, and the strongest answer to "protocols it wasn't designed for": the host loads two nets and walks away. It also gives a self-test: loop TX to RX on one pin pair and compare.
Cost: 0.94k per channel for the write-data select (the prototype also includes the counter input of item 10); about 4k for four.
Rule needed: a host write to that TX FIFO on the same clock loses. Risk is in FIFO count properties (notes/QUESTIONS-E.md, item 8, says FIFO data order is not yet proved).

**3. First-fault capture.** `STATUS` says a fault happened, not where. Add one register: `{valid, kind, row}`, frozen at the first fault until `CLR_FAULT`. For `OVERFLOW` the row is the lowest producer; for `PINCLASH` the losing row. 1.5k. An agent that has never seen the chip can then read "row 17 overflowed" and map it to a source line with the assembler's symbol table. Cheapest item on the list for a blind round. The ID and size registers at 0x79 to 0x7F already cover "what chip is this".

**4. Breakpoint.** A place mask (32 bits) and a row mask (48 bits). RUN clears on the clock a masked place becomes marked or a masked row fires. With the existing STEP and MARK this is a full debugger: run to a place, read the marking, step. 4.9k as flops, about 3.5k as latches. Place mask alone is about 1.8k (est.) if area is short. It reuses the halt-on-fault path, so the formal property is a copy.

**5. Counter INC.** `CA` has one spare mode code, so no config bits. A counter becomes a counted place: credits, retries, pulse and event counts, the run-length counter that CAN and USB bit stuffing need. 56 um2 per counter measured (1,446 to 1,502). Two rows acting on one counter in one clock already resolve "lowest wins" (notes/QUESTIONS-A.md, item 7) and pncheck already lints it. This replaces weighted arcs (item 14).

**6. Fairness without hardware.** `nets/README.md` records that sender B can starve. A net fix works today: one place `LAST_A`, set by A's start row, which also has an inhibitor arc on it; B gets a second start row that consumes it; a row `LAST_A ->` (no output) guarded "B's TX FIFO empty" clears it when B has nothing to send. Cost: 1 place, 2 rows. An AI agent ran it on the Python model: frames alternate A B A B, data intact, no faults, A alone does not stall, and pncheck passes every property in 32 states. The net is in `notes/ideas-proto/fair_two_senders.pn`. For N senders the same pattern needs N places.

**7. Live load.** **Withdrawn 24 Dec:** on the finished layout a new row bit can take longer than a clock to settle, so rows must not be written while the engine runs (TIMING.md, section 7). The original idea was: a row whose IN places hold no token cannot fire, and rule 5 of notes/QUESTIONS-A.md makes an all-zero row inert. So the host can write a second protocol into free rows while the first keeps running, then start it with `TOKEN_SET`. No new hardware. What is needed: a loader rule (write a row's IN words last; clear them first when reusing a slot), a test that a running UART keeps exact bit timing during the load, and the formal properties run with config writes free (already the default, notes/QUESTIONS-E.md, item 9). Demo: "add I2C to a chip that is mid-transfer". notes/QUESTIONS-B.md, item 8, applies: pncheck's result covers the new image only if the combined net is checked.

**8. Wait timeouts.** These need no new hardware: from one place, a guarded row races a plain timed row; whichever is ready first takes the token. Zero area. Worth one named example each in the net library: I2C stuck-bus timeout and the Modbus 3.5-character gap. **Built 23 Dec:** `nets/i2c_timeout.pn`, `nets/modbus_rx.pn`, `sw/tests/test_timeouts.py`.

## LATER

**9. CRC per channel.** Bit-serial, 16 bits, programmable polynomial, updated on every `SHIFT` in wire order (so LSB-first reflected CRCs need no second circuit). Enables CAN CRC-15, 1-Wire CRC-8, SMBus PEC, Modbus CRC-16, SD CRC-7/16. 2.57k per channel, 10.3k for four; `DG` and `DA` each need one more bit for "CRC == 0" and "load CRC into the shift register": 96 latches, about 3k (est.). Verification is the cost: new model semantics, five reference polynomials, both bit orders. PetriChip is about concurrency. Build it only if items 1 to 5 are done by 31 Dec. Until then the host reads the bytes and checks the CRC.

**10. Counter capture.** A `DA` code that pushes a counter value into the FIFO. With INC and a timed self-loop this measures pulse widths in units of N+1 clocks: baud detection, IR and DHT22 capture. The data select is already in item 2's mux; it needs the extra `DA` bit, so it rides with item 9. Receive decoding of width-coded bits does not need it: "rise, wait T, shift" samples the pin at T.

**11. Referee mask.** A mask register per mutex; a sticky fault if two masked places are marked together. It covers what pncheck cannot: host `TOKEN_SET` while running (notes/QUESTIONS-B.md, item 8) and nets loaded unchecked. 3.0k per mask. `OVERFLOW` already catches most broken nets, so this is second-line. Two masks if area remains after item 9.

## NO

**12. Token recorder.** The memory dominates: 32 entries of 16 bits cost 44.9k. And 16 bits can log only the lowest row that fired, while several rows firing on one clock is the point of the chip; an honest log needs 48 bits per entry. Alternative at zero area: the chip is deterministic and the model is bit-exact, so capture the pins and replay in the model for exact history; use STEP plus `FIRED` for on-chip proof.

**13. Hardware round-robin.** A two-way priority chain measured 74.7k against 40.3k for lowest-wins. It only flips direction, so a middle row can still starve. Item 6 does the job.

**14. Weighted arcs.** Every IN and OUT bit becomes a number and the step matrix, already a hotspot (15.2k generic cells), multiplies. Item 5 gives counting where it is needed.

**15. Row-disable mask.** 3.7k. Item 7 shows it is not needed.

**16. Open drain.** SPEC 1.2 already has `RELEASE` and `OD_DATA`. One tool gap: pins 8 to 14 have no output enable (notes/QUESTIONS-A.md, item 10), so the assembler should reject open-drain actions there.

## Two cheap ways to recover area

1. **Lean pins and overflow** (the hotspot note in notes/QUESTIONS-D.md; the `lean` switch already in `hw/src/config.ml`). Pins take the OR of acting slots instead of lowest-wins, and two producers into one place are not flagged. The area runs: 680.4k to 639.5k, **-40.9k um2**. Identical on every net pncheck accepts. With item 3 the fault story stays readable.
2. **FIFO depth 8 to 4.** Measured 13.0k to 7.1k per channel: **-5.8k each**. Item 1 already spends this; at 2 channels it returns 11.7k.

If more is needed, SPEC 1.6's own order applies: 40 rows, then 24 timed rows.

## Open points for the owner

- Item 1's FIFO depth (4 or 8) waits on `notes/AREA.md`.
- Item 2 pairs channels 0-1 and 2-3. A free partner index costs 2 more config bits per channel.
- Items 2 to 5 change the model, the RTL, the formal properties and the register map, so each decision needs a line in notes/QUESTIONS-A.md, -D.md and -E.md.
