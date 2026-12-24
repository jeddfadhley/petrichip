# 10 Mbit Ethernet on PetriChip: what fits

A study of 23 Dec 2026. No hardware was changed for it. The experiments are in `notes/ethernet-proto/`, and they ran on the Python model only.

## Answer

- **Sending works for one fixed frame shape.** `rmii_tx.pn` sends a valid 64-byte broadcast frame over RMII on the model. The host chooses 16 of the 64 bytes.
- **It fills most of the chip.** It uses 30 of the 40 rows, 26 of the 32 places, 4 counters and all 4 channels.
- **Receiving does not work.** At most the first 16 to 23 bytes of a frame can be kept, so no frame can be checked.
- **The host link is the limit.** Section 2 has the rates. A CRC-32 unit in hardware would not change them.
- **The net is an experiment and stays outside the library.** It needs the chip to run on the Ethernet PHY's own 50 MHz clock.

## What is confirmed and what is not

| Item | Status |
|---|---|
| LAN8720A RMII timing (Table 5.10, 5.11) | Read in the datasheet PDF |
| RMII rules as quoted by TI SNLA076A (sections 3.1 to 3.6, timing table) | Read in the PDF |
| RMII Specification rev 1.2 itself | **Not read.** The only copy found would not download. Numbers come from the two documents above |
| IEEE 802.3 clauses 4, 14, 22 | **Not read** (not openly accessible). Values marked "memory" or "vendor" |
| Tiny Tapeout I/O and clock numbers | Read on tinytapeout.com. They are SKY130-era measurements. **No IHP shuttle figure was found** |
| IHP pad delay | Search snippet of the IHP PDK docs only, page not opened |
| Transmit net | Ran on the Python model, and in lockstep with the chip's RTL for 13,858 clocks (24 Dec 2026). Not at gate level, no PHY |

## 1. Interfaces

Chip facts used: 50 MHz clock (20 ns), inputs pass a two-flop synchroniser, pin-in to pin-out is 3 clocks (SPEC 1.3), outputs change on the clock after a row fires.

Tiny Tapeout I/O, from https://tinytapeout.com/specs/gpio and https://tinytapeout.com/specs/clock/ (SKY130 pads, one TT3.5 die at 22 C): maximum output frequency 33 MHz, maximum input 66 MHz, worst round trip through the mux 20 ns, pin-to-pin variance under 2 ns, clock insertion delay up to 10 ns. IHP 4 mA pad: 1.48 ns at 1 pF, 5.38 ns at 10 pF (IHP PDK docs, https://ihp-open-pdk-docs.readthedocs.io/en/latest/contents/io_library/02_drive_strength.html, snippet only).

### RMII at 10 Mbit

Signals: REF_CLK (50 MHz, in), TXD[1:0], TX_EN (out), RXD[1:0], CRS_DV (in), RX_ER (in, may be ignored). MDIO is not needed if the PHY is strapped to 10 Mbit full duplex. Chip pins: 3 out for transmit, 3 in for receive.

| Requirement | Value | Source |
|---|---|---|
| REF_CLK | 50 MHz +/-50 ppm, duty 35 to 65% | SNLA076A 3.1 (quoting RMII 1.2), https://ti.com/lit/pdf/snla076 |
| REF_CLK at the LAN8720A | 50 MHz +/-50 ppm, duty 40 to 60%, jitter 150 ps p-p | LAN8720A rev 1.4 Table 5.11, https://ww1.microchip.com/downloads/en/DeviceDoc/8720a.pdf |
| TXD, TX_EN setup / hold to REF_CLK rising | 4.0 ns / 1.5 ns | LAN8720A Table 5.10 (REF_CLK In mode) |
| The same on a DP83848 | 4 ns / 2 ns | SNLA076A timing table (T2.26.2, T2.26.3) |
| RXD, CRS_DV output valid / hold from REF_CLK | 14.0 ns max / 3.0 ns min | LAN8720A Table 5.10 |
| 10 Mbit transmit | TXD "must be stable for 10 clocks", so the PHY can sample every 10th cycle | SNLA076A 3.6 |
| 10 Mbit receive | RXD "may be sampled every 10th cycle"; 00 after CRS_DV until data is decoded, then preamble 01 | SNLA076A 3.3.2 |
| End of frame | CRS_DV can toggle at 2.5 MHz while buffered data drains | SNLA076A 3.1 |
| RMII spec copy | https://forums.parallax.com/discussion/download/130139/rmii_rev12.pdf | not read |

Can the chip meet it?

- **Rate: yes.** A di-bit is 10 clocks. TXD toggles at 2.5 MHz at most, far under 33 MHz. The 50 MHz clock input is under 66 MHz.
- **Transmit setup and hold: only after a measurement on silicon.** The chip's outputs change some delay after the board clock: clock insertion (up to 10 ns) plus flop, mux and pad (the TT page measured 20 ns for a full round trip). That is 10 to 25 ns, so about one clock period, and it is not known to better than several ns. The PHY forbids changes from 4 ns before to 1.5 ns after each rising edge: 5.5 ns of every 20 ns, 28% of the possible phases. If the chip lands there, the fix is a delayed or inverted REF_CLK to the PHY (inverting moves the phase by 10 ns). Nothing in the chip can adjust it.
- **Receive sampling: yes.** A di-bit is stable for 200 ns and the net can sample 5 clocks after an edge, so there is about +/-80 ns of margin. Setup and hold at the pad do not matter at 10 Mbit.
- **3-clock latency: not relevant.** RMII transmit does not react to an input.
- **Clock source: a board problem.** The demo board's microcontroller makes the clock with PWM or PIO. Its jitter is not specified and the LAN8720A allows 150 ps. The safer wiring is a PHY module's 50 MHz oscillator driving both the PHY and the chip's clock pin.
- **100 Mbit: no.** A di-bit per clock leaves no clock for a byte reload, and the host link is 32 times too slow.

### MII at 10 Mbit

Signals: TX_CLK and RX_CLK (2.5 MHz, from the PHY), TXD[3:0], TX_EN, RXD[3:0], RX_DV, CRS, COL. Pins: 5 out and 1 in for transmit, 6 in for receive.

| Requirement | Value | Source |
|---|---|---|
| TX_CLK, RX_CLK at 10 Mbit | 2.5 MHz (400 ns) | DP83848 datasheet, https://ti.com/document-viewer/DP83848H/datasheet (snippet) |
| TXD, TX_EN to TX_CLK rising at 10 Mbit | 25 ns setup, 0 ns hold | TI DP83561-SP datasheet (vendor, snippet) |
| 802.3 22.3.1: MAC drives TXD 0 to 25 ns after TX_CLK rising | memory, **not confirmed** | |
| 802.3 22.3.2: RXD 10 ns setup, 10 ns hold to RX_CLK | memory, **not confirmed** | |

Can the chip meet it? The net waits for a TX_CLK fall, then changes the data. The change appears 3 clocks later, plus up to 1 clock of sampling uncertainty and the output delay: 70 to 105 ns after the fall, so 95 to 130 ns before the next rise. That meets the vendor's 25 ns setup and 0 ns hold. It does **not** meet the 0 to 25 ns window as I remember it from 802.3, so it is "works with real PHYs, not to the letter".

MII has one real advantage: the chip clock is independent of the PHY, so it still works at 40 MHz. Its costs: 4 data lanes need all 4 channels for one run of data, about 30 rows (not built), and a PHY board with MII pins (the LAN8720 is RMII only). The data-rate limit of section 2 is the same.

### Direct 10BASE-T (Manchester)

Signals: TD+ and TD- through series resistors and a transformer, RD+/RD- through a comparator. A bit is 100 ns, a half bit 50 ns.

| Requirement | Value | Source |
|---|---|---|
| Transmit jitter | under +/-5.5 ns in the compliance test | TI SNLA266B (snippet), https://www.ti.com/document-viewer/lit/html/SNLA266B/GUID-28B42160-71A8-4118-8A23-1A57315F876C |
| Link pulses | every 16 ms +/-8 ms, line at 0 V between | UNH IOL, https://www.iol.unh.edu/sites/default/files/knowledgebase/ethernet/10basetmau.pdf (snippet) |
| 802.3 clause 14 text (jitter with and without the cable model, receiver tolerance) | **not read** | |

Can the chip meet it? **No at 50 MHz.** A half bit is 2.5 clocks. The nearest split is 2 + 3 clocks, which puts every mid-bit edge 10 ns from its place, against a limit near 5.5 ns. It also needs an analogue front end, an idle 0 V level that two CMOS pins give only by both driving the same level, and link pulses (16 ms is 800,000 clocks, more than a 16-bit delay, so a counter loop). Receive would have 2.5 samples per half bit: not enough to recover the clock. At a 40 MHz chip clock a half bit is exactly 2 clocks, so transmit timing would be exact, but every other problem stays. Not pursued.

## 2. Data rate

10 Mbit is 1.25 MB/s: one wire byte every 40 clocks.

The host link (SPEC 1.4) moves one FIFO byte per 16-bit word at SCK = clk/8: 128 clocks per byte, **390,625 bytes/s, 31% of what the wire needs**. With the command byte and a 16-clock CS gap per 4-word burst it is 148 clocks per byte, 27%.

So the FIFOs drain 3.2 times faster than the host can fill them:

| Storage | Wire bytes before underrun (host streaming at full SPI speed) |
|---|---|
| Two lane FIFOs, depth 4 (today, one channel pair) | 8 |
| Depth 8 | 20 |
| Depth 16 | 40 |
| Depth 32 | 84 |
| All four FIFOs, ideal interleaving, no command overhead (bound: 16 / (1 - 40/128)) | 23 |

First four rows: `run_rmii_tx.py` (`stream_limit`). A frame is at least 64 bytes, so **the host cannot stream a frame**. An underrun mid-frame cannot be repaired: the PHY sends whatever is on the pins.

What does work: the host supplies only the bytes that vary, before the frame starts, and the net makes every constant field with timed rows. Constant fields cost no data at all: preamble, SFD, a broadcast destination and zero padding are just "hold these levels for N clocks".

| Field | Bytes | Who makes it |
|---|---|---|
| Preamble 7 x 55, SFD D5 | 8 | net (TXD0 high 310 clocks, then TXD1 high) |
| Destination ff:ff:ff:ff:ff:ff | 6 | net (both high 240 more clocks) |
| Source, EtherType | 8 | host, channel pair A |
| Payload | 4 | host, channel pair B |
| Zero padding | 42 | net (both low 1680 clocks) |
| FCS | 4 | host (CRC-32 in software), channel pair B |

Host duties:

- **Framing and minimum length.** The frame shape is fixed by the net: always 64 bytes. The host writes exactly 4 bytes to each of the four FIFOs, then starts the frame with `TOKEN_SET`. A wrong count gives a bad frame, which the receiver drops.
- **Preamble.** Nothing: the net makes it.
- **Inter-frame gap (9.6 us = 480 clocks).** Refilling 16 bytes and the start write take 2,562 clocks (51 us) at full SPI speed, so the gap is met by construction. Measured period 5,442 clocks: 9,188 frames/s at best.
- **No real-time duty.** Nothing is written during the frame. A variant that refills during the padding would carry more payload, but needs the host to hit a 30 us window, so it was not used.

**What is left for receive:** 4 RX FIFOs x 4 bytes = 16 wire bytes. Reading costs the same 128 clocks per byte, so with ideal host timing about 23 bytes can be captured, realistically 16: destination, source, EtherType and 2 payload bytes. The rest overruns.

## 3. CRC-32

**Host:** `zlib.crc32` over the 60 bytes, sent low byte first. Free. The run in section 4 does this.

**Hardware**, with the IDEAS.md method (stand-alone circuit, yosys, IHP SG13CMOS5L typical library, flops, before placement): `notes/ethernet-proto/crc32_proto.v`, `synth.sh`, `results.txt`.

| Circuit | Cells | Area um2 |
|---|---|---|
| CRC-32, one di-bit per step, shift-out for the FCS, "frame good" compare | 151 | 2,720 |
| CRC-32, one bit per step | 145 | 2,611 |
| For scale: IDEAS item 9, 16-bit programmable CRC | 119 | 2,566 |
| 64-byte frame buffer as flops | 1,435 | 41,863 |
| 16-byte buffer as flops | 323 | 10,349 |

Integrated, the CRC needs a source select (which two pins or channels feed it), a way onto the pins (pin-action mode 7 is spare, so no new row bits), and clear/enable control. `notes/FEATURES.md` found stand-alone figures of this kind 60% low, so about **5k um2 (est.), 0.4% of the core**. The new pin-action mode sits on the pin path, which was 6.2 ns short at the slow corner in the first layout (`notes/TIMING.md` 1).

It buys little. On transmit it frees 4 of the 16 host bytes. On receive it could report "FCS good" for a frame the chip cannot store, and nothing else. It does not touch the 3.2x rate gap. **No.**

What would close the gap is storage for a whole frame: 41.9k um2 as flops, about 27k as latches (0.65x, IDEAS.md), over 2% of the core for one protocol. **No.**

## 4. Two-bit lockstep: works on the model

A row has one channel field, so one row cannot drive TXD0 and TXD1 from two channels. Two rows on the same clock can. The net forks one token per lane; each lane has its own channel and bit counter and the same delays, so the two lanes fire on the same clocks for the whole frame. The lanes join again for the padding and for the end of the frame. The host splits each wire byte: even bits to lane 0, odd bits to lane 1, two wire bytes per FIFO byte.

`notes/ethernet-proto/rmii_tx.pn`, preset feat-safe (P32 R40 T24, lean):

| | Used | Of |
|---|---|---|
| Places | 26 | 32 |
| Rows | 30 | 40 |
| Rows with a delay | 11 | 24 timed slots |
| Counters | 4 | 8 |
| Channels | 4 | 4 |

Run (`python3 notes/ethernet-proto/run_rmii_tx.py`, about 1 s), with the host limited to the real SPI rate (8 clocks per bit, command byte, 16-clock CS gap assumed):

- Two frames sent back to back. Each is TX_EN high for exactly 2,880 clocks (57.6 us), 64 bytes after the preamble, FCS correct, payload as queued. No faults, no overruns.
- Gap between frames 2,562 clocks (51.2 us; minimum 480).
- The decoder is `rmii_decode.py`: written separately, takes only (TX_EN, TXD0, TXD1) per clock, imports nothing from the model, and has its own bit-serial CRC-32 (the host uses zlib). It checks that every di-bit is stable for all 10 clocks, whole bytes, preamble, SFD, length, FCS and the gap. It rejects a one-clock glitch and a flipped di-bit (both tested).
- pncheck with GO marked at reset (`check_rmii_tx.py`): 4,018 states, complete. 1-safety PASS, PINCLASH PASS, counter exclusion PASS, deadlock PASS. Home-state FAIL is intended: the host injects GO, so the start marking does not come back by itself.

Limits of this result:

- **Simulation only.** One frame shape ran on the RTL in cosim (24 Dec 2026): 13,858 clocks, none different from the model. Not run at gate level. No PHY model: the decoder checks logic levels per clock, not setup and hold.
- The first version failed pncheck's PINCLASH and counter checks with false alarms, because the checker ignores delays. The net was restructured (lanes do their preloads in sequence; lane 1 waits for a token from the SFD row) so the checker can prove them. That cost 1 row and 2 places.
- The destination is fixed to broadcast and the payload to 4 bytes. A unicast destination needs 6 more host bytes that the FIFOs do not have.
- Lockstep depends on both lanes counting the same clocks. Nothing re-aligns them if the host injects GO twice or underfills a FIFO.

## 5. Receive

The pin side is easy at 10 Mbit. Preamble is di-bit 01 and the SFD ends with 11, so "RXD1 rises while CRS_DV is high" marks the last preamble di-bit. From there two lanes sample every 10 clocks, 5 clocks after the edge.

The hard parts, in order:

1. **Storage and drain.** 1.25 MB/s in, 0.39 MB/s out, 16 bytes of FIFO. Only the first 16 (ideal host: 23) bytes of a frame survive. No full frame, so no FCS check in the host, so no proof that anything was received correctly.
2. **Rows.** Sync, two lanes over two channel pairs and end detection come to about 22 rows and 16 places (est., not built). With the 30-row transmit net that is 52 rows on a 40-row chip. Transmit and receive do not fit together.
3. **End of frame.** CRS_DV toggles at 2.5 MHz while the PHY drains its buffer (RMII 1.2). A net must treat "low for more than one di-bit" as the end.
4. **Real traffic.** On a live network the chip would see every broadcast frame. With no address filter and 16 bytes of storage it overruns almost at once.

A "header sniffer" (capture the first 16 bytes of one frame, then stop) is the most that is realistic. **Not realistic as Ethernet receive.**
