# Task: Intel MCS-48 external program-fetch bus on Chronium (Round 5)

**Protocol.** Intel MCS-48 (8048/8035/8049/8039) external program memory fetch. Public spec:
Intel data sheet "8048AH/8035AHL/8049AH/8039AHL/8050AH/8040AHL HMOS Single-Component 8-Bit
Microcomputer" (210970): "A.C. Characteristics" (11 MHz column), waveform "Instruction Fetch From
External Program Memory"; "MCS-48 Family User's Manual" (9800270), "Expanding the MCS-48 System",
"External Program Memory". Copies: http://www.bitsavers.org/components/intel/MCS48/
You have no network; the facts below are the ones the judge relies on.

**Your role.** The whole bus side of one fetch: you play an 8039/8049 at an
11 MHz crystal *and* its external program memory, i.e. you put the fetch
address, ALE, /PSEN and the fetched program byte on the wires.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** ALE on 8 = uo_out[0]; /PSEN on 9 = uo_out[1]; P2.0-P2.3 (A8-A11) on
10-13 = uo_out[2..5] (A8 on 10). BUS D0-D7 on uio pins 0-7 (D0 on pin 0): on
real hardware the CPU and the memory both drive it; here only you do. A uio
pin you release reads 1 (pulled up). Pin 14 is unused.

**Settings fixed for this test.** 11 MHz part (t = 90.9 ns, cycle 15t = 1.36 us), 12-bit address A0-A11.

**One message.** A dict `{"addr": a, "data": d}`: `a` 0..4095 is the program
address fetched, `d` 0..255 is the byte the memory returns.
Example: `{"addr": 0x7A3, "data": 0x2C}`.
**Payload bits of one message:** 20 (12 address + 8 data).

**What one message must put on the wire** (data sheet fetch waveform; User's
Manual, External Program Memory). One machine cycle per message, in order:
1. Address out: A0-A7 on BUS (D0 = A0 ... D7 = A7, active high), A8-A11 on
   P2.0-P2.3 (P2.0 = A8).
2. ALE pulses high; the external latch takes A0-A7 on ALE's falling edge.
3. BUS stops carrying the address; /PSEN (active low) goes low.
4. The memory puts the byte `d` on BUS (D0 = bit 0), and keeps it there
   until /PSEN has gone high again; the CPU reads it on /PSEN's rising edge.
ALE stays low from its falling edge until /PSEN has risen. A8-A11 stay
valid for the whole cycle (they are not latched). Between messages: ALE
low, /PSEN high, BUS released or at any value. Extra ALE pulses without a
/PSEN pulse (non-fetch cycles) are allowed but must meet tLL and tCY.
No other /PSEN pulses. Messages may be separated by any idle time.

**Timing limits the judge checks** (A.C. Characteristics, 11 MHz column; an
edge is the first 20 ns sample at the new level):
- tLL ALE pulse width >= 150 ns. tLAFC2 ALE falling to /PSEN falling >= 60 ns.
- tAL address setup to ALE falling >= 70 ns (A0-A7 on BUS and A8-A11); tLA address hold on BUS
  after ALE falling >= 50 ns; A8-A11 unchanged from tAL before ALE falls until /PSEN rises.
- tCC2 /PSEN low width >= 350 ns. tCA2 /PSEN rising to next ALE rising >= 320 ns.
- tRD2 /PSEN falling to data valid <= 210 ns; tDR data hold after /PSEN rising >= 0 ns: the byte
  is unchanged from 210 ns after /PSEN falls up to and including the first sample with /PSEN high.
- tCY cycle time, ALE rising to next ALE rising >= 1.36 us.

**The other side.** None: no replies. You produce the memory's byte yourself.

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
