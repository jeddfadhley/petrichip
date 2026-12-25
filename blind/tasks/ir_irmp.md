# Task: NEC infrared remote transmitter on PetriChip (Round 5)

**Protocol.** NEC infrared remote control code (pulse-distance coding), as sent by the NEC uPD6121/uPD6122 remote-control transmitter ICs. Public spec: the uPD6121/6122 data sheet (NEC Electronics; "transmission code" format and REM output waveform figures: leader, custom code, data code, repeat code, 108 ms frame cycle), and its common public summary https://www.sbprojects.net/knowledge/ir/nec.php ("Protocol", "Extended NEC protocol", "Repeat codes"). You have no network; the facts below are the ones the judge relies on.

**Your role.** The remote control (transmitter). You drive the *demodulated* IR signal, as the output of an IR receiver module shows it: no 38 kHz carrier on the pin.

**Chip clock.** 50 MHz (one clock = 20 ns). Net timing must be right at this clock.

**Pins.** IR signal on pin 8 = uo_out[0]. Active low: **high = idle / no light, low = carrier burst ("mark")**. Nothing else is used. Pin 8 starts low after reset, or high after reset(start_high=True) (manual section 5.3). If it starts low, set it high in setup(); it must be high for at least 10 ms before the first leader.

**Settings fixed for this test.** NEC, extended (16-bit) custom code, 8-bit data code, unit T = 562.5 us (9 ms / 16), active-low baseband output.

**One message.** A dict `{"address": A, "command": C, "repeats": R}`: A = 16-bit custom code 0..0xFFFF (any value; for classic 8-bit NEC addresses the high byte is the low byte inverted, but you send A as given), C = data code 0..0xFF, R = number of repeat codes 0..3 (a key held for R more frame cycles). Example: `{"address": 0x04FB, "command": 0x08, "repeats": 2}`. A test has 8 messages and at most 12 transmissions. **Payload bits of one message:** 16 (A) + 8 (C) + 2 (R) = 26, so at most 8 host words.

**What one message must put on the wire** (data sheet; sbprojects "Protocol").
1. One data frame: leader = 9 ms mark, 4.5 ms space; then 32 bits; then one final 562.5 us mark (stop burst), then idle high. The 32 bits, in this order, each byte **LSB first**: A bits 0-7, A bits 8-15, C, then C inverted (bitwise NOT of C, the check byte). Every bit is a 562.5 us mark followed by a space: 562.5 us for a 0 (1.125 ms bit period), 1687.5 us for a 1 (2.25 ms bit period).
2. Then R repeat codes ("Repeat codes"): each is a 9 ms mark, a 2.25 ms space and one 562.5 us mark, then idle high.
3. Frame cycle 108 ms: each repeat code starts 108 ms after the start of the transmission before it (data frame or repeat code). The next message's data frame may not start earlier than 108 ms after the start of the last transmission of the previous message (later is allowed). Between transmissions the line is idle high. Send the messages in the order given.

**Timing limits the judge checks** (all from the data sheet / sbprojects figures; tolerance +-5 % on every duration, see the note below):
- leader mark 9 ms; leader space 4.5 ms (data frame) or 2.25 ms (repeat code);
- every mark after the leader 562.5 us; bit spaces 562.5 us (0) or 1687.5 us (1);
- exactly 32 bits plus the stop burst per data frame; exactly one mark after a repeat code's space;
- repeat code start = previous transmission start + 108 ms (+-5 %);
- data frame start >= previous transmission start + 108 ms (-5 %);
- the line is high between transmissions and at the end of the run. Note: the data sheet derives every time from the transmitter's ceramic resonator and gives no explicit tolerance; this test fixes +-5 %. The often quoted rounded values 560 us / 1690 us are inside it.

**The other side.** None (a receiver only listens).

**Run length.** The whole run must end within 160,000,000 clocks (3.2 s). On the 108 ms cycle the test needs about 1.3 s. After finish() returns, 50 ms of idle are recorded; finish() should return once the last stop burst is on the wire.

**Host.** Your handin.py defines `async def setup(bench)` (load and start your net, set idle pin levels; it does not see the messages), `async def send(bench, msg)` (called once per message, in order) and optionally `async def finish(bench)` (return when the last message is on the wire). In send() the host may write at most ceil(payload bits / 8) + 4 words to the chip per message, and finish() at most 4; reads are free. Host words carry the message's fields as given (split into bytes or words as you like): no line coding, bit timing, checksums or other protocol work on the host, and no writes to pin registers or pin configuration after setup(). Pins move only by your net.

**Judging.** The hidden test draws the messages, runs your hand-in on the reference model at this clock, records every pin on every clock, and checks the recording with an independent decoder of this protocol and the limits above. It then reruns the same hand-in on the chip's RTL. You get one hand-in; there is no second. 