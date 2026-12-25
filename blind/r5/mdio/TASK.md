# Task: MDIO management controller (STA) on Chronium (Round 5)

**Protocol.** MDIO/MDC, the MII management interface of Ethernet. Public spec:
https://standards.ieee.org/ieee/802.3/10422/ (IEEE Std 802.3-2022, Clause 22:
22.2.2.13 MDC, 22.2.2.14 MDIO, 22.2.4.5 management frame structure with
Table 22-10, 22.3.4 MDIO timing). Clause 45 frames are not used.
You have no network; the facts below are the ones the judge relies on.

**Your role.** The STA (station management entity): you drive MDC and send Clause 22 frames.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** MDC on pin 8 = uo_out[0] (only you drive it). MDIO on uio pin 0:
shared with the PHYs, pulled up when nothing drives it; the PHYs only pull it low.

**Settings fixed for this test.** Clause 22 frames (ST = 01), MDC at 2.5 MHz
(the 400 ns minimum period), full 32-bit preamble before every frame (the
PHYs do not accept suppressed preambles).

**One message.** A dict, one management transaction:
`{"op": "write", "phy": P, "reg": R, "data": D}` or `{"op": "read", "phy": P, "reg": R}`,
P and R in 0..31, D in 0..65535. Example: `{"op": "write", "phy": 31, "reg": 4, "data": 0x01E1}`.
**Payload bits of one message:** 1 (read/write) + 5 (PHYAD) + 5 (REGAD),
+ 16 for a write's data: 27 for a write, 11 for a read.

**What one message must put on the wire** (22.2.4.5, Table 22-10), one bit
per MDC cycle, every field most significant bit first:
PRE: 32 ones (22.2.4.5.2); ST: 01 (22.2.4.5.3); OP: 10 = read, 01 = write
(22.2.4.5.4); PHYAD: 5 bits (22.2.4.5.5); REGAD: 5 bits (22.2.4.5.6);
TA (22.2.4.5.7): for a write you drive 10; for a read you release MDIO for
both TA bits (the PHY drives the second one 0); DATA: 16 bits, bit 15 first
(22.2.4.5.8); for a read the PHY drives them and MDIO must stay released.
Between frames MDIO is released (IDLE, high impedance, 22.2.4.5.1);
messages go out in order, one frame each. The receiver samples MDIO on the
rising edge of MDC.

**Timing limits the judge checks.**
- MDC high time >= 160 ns, low time >= 160 ns, period (rising edge to
  rising edge) >= 400 ns, for every MDC pulse (22.2.2.13, 22.3.4).
- MDIO driven by the STA: setup >= 10 ns before and hold >= 10 ns after each
  rising MDC edge (22.3.4, Figure 22-17). At 20 ns per clock: MDIO must not
  change on the same clock as MDC rises.
- Read frames: MDIO released in the first TA bit, so it reads 1 there (22.2.4.5.7).
- The whole run, setup included, must finish within 1,000,000 clocks (20 ms).

**The other side.** 32 PHYs, one at every PHYAD 0..31, each with 32 plain
16-bit registers (a write stores the data; a read returns the last value
written, or a fixed power-up value). A PHY samples MDIO on the rising MDC
edge and needs >= 32 preamble ones. On a read it drives each TA/data bit
200 ns after the rising MDC edge (within 22.3.4's 0..300 ns, Figure 22-18)
and releases MDIO 200 ns after the rising edge of the last data bit. You
need not return read data to the host.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
