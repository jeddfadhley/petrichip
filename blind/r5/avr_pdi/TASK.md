# Task: AVR PDI programmer on Chronium (Round 5)

**Protocol.** Atmel/Microchip XMEGA Program and Debug Interface (PDI). Spec: XMEGA AU manual, Atmel-8331,
chapter "PDI - Program and Debug Interface" (PDI Physical: Enabling, Disabling, Frame format, Serial
transmission and reception, Direction change; Instruction set; CTRL register), https://ww1.microchip.com/downloads/en/DeviceDoc/Atmel-8331-8-and-16-bit-AVR-Microcontroller-XMEGA-AU_Manual.pdf
; also app note AVR1612. You have no network; the facts below are the ones the judge relies on.

**Your role.** The programmer: you drive PDI_CLK and send instructions; a PDI target answers loads.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** PDI_CLK (the target's RESET pin) on 8 = uo_out[0]. PDI_DATA on uio pin 0, pulled up, shared
with the target: drive it while you send, release it (output enable off) while the target sends.

**Settings fixed for this test.** PDI_CLK 1 MHz (50 clocks per period). Frames 8 data bits, even parity,
2 stop bits. Guard time 128 bits after enabling (CTRL changes it, below). Multi-byte values little-endian.

**One message** = one PDI instruction, a dict (ints are unsigned, `a`/`d` = asize/dsize in 1..4 bytes):
`{"op":"LDS"|"STS","asize":a,"dsize":d,"addr":<a bytes>}` (+ `"value":<d bytes>` for STS);
`{"op":"LD","ptr":p,"dsize":d,"items":n}`; `{"op":"ST","ptr":p,"dsize":d,"values":[<d bytes> x n]}`
(p 0..2; n = 1, or count+1 right after a REPEAT; n <= 64); `{"op":"LDCS","reg":r}`;
`{"op":"STCS","reg":r,"value":0..255}` (r 0..2); `{"op":"REPEAT","dsize":d,"count":0..63}`;
`{"op":"KEY","key":<64-bit int>}`. Example: `{"op":"STS","asize":3,"dsize":1,"addr":1048576,"value":7}`.
**Payload bits of one message:** 8 x the number of bytes you send for it (instruction byte + operands).

**What one message must put on the wire.** (Instruction set) An instruction byte, then its operand bytes:
bits 7:5 opcode LDS 000, LD 001, STS 010, ST 011, LDCS 100, REPEAT 101, STCS 110, KEY 111; bit 4 = 0.
LDS/STS: bits 3:2 = asize-1, 1:0 = dsize-1, then addr (asize bytes), STS then value. LD/ST: bits 3:2 =
ptr, 1:0 = dsize-1; ST then its n values. LDCS/STCS: bits 3:0 = reg; STCS then value. REPEAT: bits 1:0 =
dsize-1, then count. KEY: bits 4:0 = 0, then the 8 key bytes. All multi-byte operands least significant
byte first. (Frame format) Each byte is one frame: start bit 0, 8 data bits LSB first, even parity bit,
two stop bits 1. Between frames the line may idle high for any number of bits. (Serial transmission) One
bit = one PDI_CLK period, from falling edge to falling edge; the sender changes PDI_DATA after the falling
edge, the receiver samples on the rising edge. (Enabling) Before the first frame, clock at least 16
PDI_CLK cycles with PDI_DATA high. Keep PDI_CLK running (DATA idle high) between messages.

**Timing limits the judge checks.** From the first PDI_CLK falling edge to the end of the last frame:
1. At least 16 PDI_CLK cycles with PDI_DATA high before the first start bit (Enabling).
2. Every PDI_CLK period (rise to rise, fall to fall) at most 100 us: below about 10 kHz the PDI
   disables itself (Disabling). This includes gaps between messages.
3. Every PDI_CLK high and low phase at least 50 ns (10 MHz maximum PDI_CLK).
4. PDI_DATA changes only while PDI_CLK is low (Serial transmission).
5. Every frame, yours and the target's, has two high stop bits, and all 12 bits are clocked.

**The other side.** (Direction change) After the last stop bit of an LDS, LD or LDCS, the target lets G
idle bits pass (high), then sends its reply frames back to back (same frame format, two stop bits):
LDS dsize bytes, LD items x dsize bytes, LDCS 1 byte. G = 128 after enabling; after STCS to reg 2 (CTRL)
with value v, G = 128, 64, 32, 16, 8, 4, 2, 2 for v & 7 = 0..7. You must keep clocking through the guard
time and the whole reply (data released), and may start your next frame in the bit after its last stop
bit. Reply contents are the target's; you only clock them. A parity or stop error silences the target.

**Host.** Your handin.py defines `async def setup(bench)` (load and start firmware, set idle pin levels;
it does not see the messages), `async def send(bench, msg)` (called once per message, in order) and
optionally `async def finish(bench)` (return when the last message is on the wire). In send() the host
may write at most ceil(payload bits / 8) + 4 words to the chip per message, and finish() at most 4;
reads are free. Host words carry the message's fields as given (split into bytes or words as you like):
no line coding, bit timing, checksums or other protocol work on the host, and no writes to pin registers
or pin configuration after setup(). Pins move only by firmware.

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model at this clock
with a PDI target model on the pins, records every pin on every clock, and checks the recording with an
independent decoder of this protocol and the limits above. It then reruns the same hand-in on the chip's
RTL. You get one hand-in; there is no second.
