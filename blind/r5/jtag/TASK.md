# Task: JTAG (IEEE 1149.1) test bus controller on Chronium (Round 5)

**Protocol.** IEEE Std 1149.1-2013, Standard Test Access Port and Boundary-Scan Architecture:
https://standards.ieee.org/ieee/1149.1/4484/ (clause 4 TAP signals, clause 6 TAP controller, 7.1
instruction register). Bit order as in the Serial Vector Format spec (SVF rev. E, SIR/SDR). Primer:
TI SSYA002, ch. 3. You have no network; the facts below are the ones the judge relies on.

**Your role.** The test bus controller (the JTAG probe): you drive TCK, TMS and TDI of one target
TAP. You never need to read TDO.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** TCK on 8 = uo_out[0]; TMS on 9 = uo_out[1]; TDI on 10 = uo_out[2]. TDO (driven by the
target only) is uio pin 0, pulled up: never drive it. No TRST* line (reset is by TMS, below).

**Settings fixed for this test.** Target device limits (1149.1 leaves numbers to the device
datasheet; these are the target's): f_TCK at most 10 MHz, any lower rate is fine. No
Pause-DR/Pause-IR states are used.

**One message.** One scan, a dict `{"reg": r, "bits": n, "tdi": v}`: r is `"IR"` (instruction scan)
or `"DR"` (data scan); n = number of bits shifted, 2..64 for IR, 1..256 for DR; v an int, 0 <= v <
2**n. Example: `{"reg": "IR", "bits": 6, "tdi": 9}`. Messages come in any IR/DR order.
**Payload bits of one message:** n + 10 (n TDI bits, 1 bit IR/DR, 9 bits length).

**What one message must put on the wire.** TMS and TDI are sampled by the target on the rising TCK
edge (4.3, 4.4); each rising edge moves the TAP state machine (6.1) by the TMS value:
- Before the first scan: TAP reset, the first five rising TCK edges with TMS=1 (reaches
  Test-Logic-Reset from any state, clause 6), then TMS=0 to Run-Test/Idle. More than five TMS=1
  edges is fine. Reset once, at the start.
- Each message is exactly one scan, and nothing else is scanned. From Run-Test/Idle (or from
  Update-xR): TMS=1 to Select-DR-Scan; for IR one more TMS=1 to Select-IR-Scan; TMS=0 to Capture;
  TMS=0 to Shift.
- In Shift each rising edge shifts the TDI level in: n edges for n bits, the first n-1 with TMS=0,
  the n-th (last) bit with TMS=1, which moves to Exit1. Then TMS=1 to Update (the register updates
  on the falling TCK edge there), then TMS=0 to Run-Test/Idle or TMS=1 to start the next scan. Do
  not go to Pause; do not shift extra bits.
- Bit order: bit 0 of v (LSB) is shifted first, bit n-1 last (SVF SIR/SDR: the least significant bit
  is shifted first; for IR, 7.1.1: LSB nearest TDO).
- TDI outside Shift does not matter. Between scans you may idle in Run-Test/Idle as long as
  you like with TCK stopped.
- Scans in message order. After the last scan, TCK stops low.

**Timing limits the judge checks.**
- TCK period, rising edge to rising edge, >= 100 ns (f_TCK <= 10 MHz; 4.2).
- TCK high >= 40 ns and TCK low >= 40 ns, every pulse.
- TMS and TDI setup >= 10 ns before, and hold >= 10 ns after, every rising TCK edge (4.3, 4.4). On
  this trace (20 ns steps) that means TMS and TDI must not change on the same clock as TCK rises.
- TAP reset: the first five rising TCK edges of the whole run have TMS=1 (clause 6).
- TCK is low at the end of the run (4.2: TCK may be stopped at 0 indefinitely; Update latches on the
  falling edge). TCK may idle low between messages for any time.
- The whole run, host time included, must fit in 4,000,000 clocks (80 ms).

**The other side.** One target TAP. It drives TDO (not judged); it never stretches or returns the
clock. Nothing you must wait for.

**Host.** Your handin.py defines `async def setup(bench)` (load and start firmware, set idle pin
levels; it does not see the messages), `async def send(bench, msg)` (called once per message, in
order) and optionally `async def finish(bench)` (return when the last message is on the wire). In
send() the host may write at most ceil(payload bits / 8) + 4 words to the chip per message, and
finish() at most 4; reads are free. Host words carry the message's fields as given (split into bytes
or words as you like): no line coding, bit timing, checksums or other protocol work on the host, and
no writes to pin registers or pin configuration after setup(). Pins move only by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model at this
clock, records every pin on every clock, and checks the recording with an independent decoder of
this protocol and the limits above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.

