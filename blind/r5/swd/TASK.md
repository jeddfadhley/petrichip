# Task: ARM Serial Wire Debug (SWD) host on Chronium (Round 5)

**Protocol.** ARM Serial Wire Debug, SWD protocol version 1. Public spec: ARM Debug Interface
Architecture Specification ADIv5.0-ADIv5.2, ARM IHI 0031C, https://developer.arm.com/documentation/ihi0031/c/
(chapter B4 SW-DP: transfers, turnaround, idle, line reset, clocking; chapter B2: DP registers).

**Your role.** The debug host: you drive SWCLK always, and SWDIO except when the target drives it.
**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.
**Pins.** SWCLK on pin 8 = uo_out[0]. SWDIO on uio pin 0, shared with the target and pulled
up: release it (output disabled) whenever the target may drive it.
**Settings fixed for this test.** SWCLK at most 1 MHz: every SWCLK high and every low phase lasts
at least 500 ns (25 clocks). Turnaround = 1 cycle (the default). SW-DP only: no JTAG-to-SWD
sequence. At least 8 idle cycles after every transfer, the last one included.

**One message.** A dict, one of `{"op": "reset"}` (a line reset), `{"op": "read", "ap": a,
"addr": r}`, `{"op": "write", "ap": a, "addr": r, "data": d}`; a = APnDP (0 DP, 1 AP), r in
0, 4, 8, 12 (register byte address, A[3:2] = r >> 2), d in 0..0xFFFFFFFF. Example:
`{"op": "write", "ap": 1, "addr": 12, "data": 4294967295}`.
**Payload bits of one message:** reset 1, read 4 (APnDP, RnW, A[3:2]), write 36 (those + 32 data).

**What one message must put on the wire** (B4.2, B4.3). One bit per SWCLK cycle. The host writes
SWDIO on the falling edge of SWCLK; both sides sample on the rising edge; the target writes on
the rising edge. Every field is LSB first. Number a transfer's rising edges from 1 (Start):
- edges 1-8, host, request: Start = 1, APnDP, RnW (1 = read), A[2], A[3], Parity, Stop = 0,
  Park = 1. Even parity: APnDP + RnW + A[2] + A[3] + Parity has an even number of ones.
- turnaround: the host releases SWDIO after edge 8; nobody drives it until the target does.
- ACK, 3 bits driven by the target from edges 9, 10, 11, ACK[0] first; OK = 0b001 (1, 0, 0).
- write: the target releases at edge 12; edge 13 is a turnaround cycle; the host drives data
  from the falling edge after edge 13: data[0..31] at edges 14-45, the data parity (even over
  the 32 bits) at edge 46, where the transfer ends.
- read: the target drives data[0..31] from edges 12-43, parity from 44, releases at 45; edge 46
  is a turnaround cycle; the host drives SWDIO again from the falling edge after edge 46.
- idle cycle: a clocked cycle with SWDIO low (host). SWCLK may stop between messages.
- line reset: at least 50 cycles with SWDIO high, then at least 2 idle cycles.

**Timing limits the judge checks.**
1. Every SWCLK high and low phase >= 500 ns (B4.3 clocking; the 1 MHz setting).
2. Host-driven bits (request, write data and parity, idle, line reset): SWDIO is steady from one
   clock before each rising edge until the next falling edge (B4.3: host writes on the falling edge).
3. Turnaround (B4.2): the host does not pull SWDIO low from edge 8 to edge 9, nor in the
   turnaround cycles of edge 13 (write) and edge 46 (read), up to the falling edge after them.
4. Line reset: >= 50 high cycles, then >= 2 idle cycles (B4.3).
5. At least 8 idle cycles after every transfer, before any request or line reset (test setting).
6. The whole run must fit in 4,000,000 clocks.

**The other side.** A model SW-DP target (DPIDR 0x2BA01477), push-pull when it drives SWDIO.
It needs a line reset after power-on; after any line reset it answers only a DP read of
address 0 (DPIDR), which the messages always send next (B4.3). A request with a wrong parity,
Stop or Park bit gets no reply until the next line reset; a write with wrong data parity is
discarded and later transfers get FAULT (B4.2). DP registers (B2): write 0 ABORT, 4 CTRL/STAT,
8 SELECT; read 0 DPIDR, 4 CTRL/STAT, 8 RESEND, 12 RDBUFF. AP reads are posted; AP registers
are plain storage. With correct transfers every ACK is OK: your firmware may assume OK and
need not return read data or ACKs to the host.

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

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model with
the target model attached, records every pin on every clock, and checks the recording with an
independent decoder of this protocol and the limits above. It then reruns the same hand-in on
the chip's RTL. You get one hand-in; there is no second.
