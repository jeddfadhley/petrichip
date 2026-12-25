# Task: cJTAG (IEEE 1149.7) OScan1 debug-probe transmitter on Chronium (Round 5)

**Protocol.** Compact JTAG, IEEE Std 1149.7-2009 (2-pin TAP.7, OScan1 scan format), on top of the
IEEE 1149.1 TAP controller. Spec: https://standards.ieee.org/standard/1149_7-2009.html (1149.7 clauses on
escape sequences, online activation (OAC/EC/CP) and the OScan1 format; 1149.1 "TAP controller" state
diagram and "Instruction register"). You have no network; the facts below are what the judge relies on.

**Your role.** The debug and test system (DTS, the probe): you drive the clock and send scans.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.
**Pins.** TCKC on pin 8 = uo_out[0] (only you drive it). TMSC on uio pin 0 (bidirectional, pulled up;
the target drives it in the TDO bit, so you must be able to release it).

**Settings fixed for this test.** OScan1, 2-wire. TCKC at most 10 MHz. Exactly one target, which does
not drive TDO (so a released TMSC reads 1). Activation uses a 6-edge selection escape.

**One message.** One JTAG scan: a dict `{"ir": 0 or 1, "len": n, "tdi": v}`; `ir` 1 = instruction
register scan (n = 2..32), 0 = data register scan (n = 1..128); `v` is an int, 0 <= v < 2**n.
Example: `{"ir": 1, "len": 5, "tdi": 17}`. Up to ~16 messages per test.
**Payload bits of one message:** n + 8 (the n TDI bits, plus one byte for `ir` and `len`).

**What must be on the wire.**
1. Start (once, in setup or with the first message): TCKC low, then before any other TCKC pulse a
   *reset escape*: one TCKC high period with 8 or more TMSC edges. Next TCKC high period: a
   *selection escape* with exactly 6 TMSC edges (1149.7, escape sequences: edges counted while TCKC
   is high). Then 12 activation bits on TMSC, one per TCKC rising edge: OAC = 1100b, EC = 1000b,
   CP = OAC xor EC = 0100b, each field LSB first, i.e. TMSC = 0,0,1,1, 0,0,0,1, 0,0,1,0.
2. From the very next TCKC cycle on, only OScan1 packets of 3 TCKC cycles each (1149.7, OScan1):
   bit 1 = nTDI (the **inverse** of TDI), bit 2 = TMS, bit 3 = TDO, driven by the target: you
   release TMSC for that whole bit. Each packet is one TCK of the 1149.1 TAP controller.
3. After activation the TAP is in Test-Logic-Reset: send packets with TMS = 1 (any number, 0 or more)
   and then one with TMS = 0 to reach Run-Test/Idle.
4. Each message, from Run-Test/Idle (1149.1 TAP state diagram): TMS 1 (Select-DR-Scan),
   [IR only: TMS 1 (Select-IR-Scan)], TMS 0 (Capture), TMS 0 (Shift), then n packets carrying the
   TDI bits of `v` **LSB first** (bit 0 first), TMS 0 on all but the last, TMS 1 on the last (to
   Exit1), then TMS 1 (Update), TMS 0 (Run-Test/Idle). TDI in non-shift packets: any value. Do not
   use the Pause states. Between messages TCKC may stop (low) for any time.
5. After the last message, leave TCKC low.

**Timing limits the judge checks.** (1149.7 TAP.7 signalling: TMSC changes after falling TCKC,
is sampled on rising TCKC; target data-sheet values chosen for this test.)
- TCKC high >= 40 ns, low >= 40 ns, rising-to-rising >= 100 ns, every cycle (escapes included).
- TMSC stable for >= 20 ns (1 clock) before every TCKC rising edge.
- Outside the two escapes, TMSC never changes while TCKC is high (that would be an escape). A change on
  the same clock TCKC falls is allowed, except at the end of an escape.
- Inside an escape: >= 40 ns from TCKC rising to the first TMSC edge, between TMSC edges, and from
  the last edge to TCKC falling.
- TMSC reads 1 (released) at the rising edge of every TDO bit; TCKC cycles after the 12 activation
  bits come in whole 3-bit packets; TCKC is low at the end.
- Whole test, host time included: at most 4,000,000 clocks.

**The other side.** One target. It answers nothing the judge reads; it never drives TMSC, so a
released TMSC is pulled up to 1.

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
