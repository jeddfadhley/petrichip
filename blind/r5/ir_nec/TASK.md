# Task: NEC infrared remote control transmitter on Chronium (Round 5)

**Protocol.** NEC IR remote control protocol (standard, 8-bit address). Public spec:
https://www.sbprojects.net/knowledge/ir/nec.php (SB-Projects "NEC Protocol": Features,
Modulation, Protocol, Repeat codes), with the timing of NEC's µPD6121/6122 transmitter
IC data sheet (455 kHz resonator: T = 562.5 µs, carrier fosc/12, 108 ms frame cycle).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The remote control: you drive the IR LED.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** LED drive on pin 8 = uo_out[0]: high = LED on, low = LED off. It must be low
whenever nothing is being sent (before, between and after transmissions). No other pins.

**Settings fixed for this test.** Standard NEC (address followed by its inverse; not the
16-bit extended address). Carrier 38 kHz (Features, Modulation). Pin is the modulated
LED drive, not a demodulated receiver output.

**One message.** A dict `{"address": a, "command": c, "repeats": r}`: a and c are ints
0-255, r an int 0-3 = the number of repeat codes to send after the frame (the key is held
down that long). Example: `{"address": 0x04, "command": 0x08, "repeats": 1}`.
**Payload bits of one message:** 8 (address) + 8 (command) + 2 (repeats) = 18.

**What one message must put on the wire.** (Protocol, Modulation, Repeat codes)
- A *mark* is a burst of 38 kHz carrier (LED pulsed on/off); a *space* is LED off.
- One frame: mark 9 ms, space 4.5 ms; then 32 bits; then a final mark 562.5 µs.
- Bits, in order: address, inverted address, command, inverted command, 8 bits each,
  **least significant bit first**. Every bit is a 562.5 µs mark followed by a space:
  562.5 µs for a 0 (bit time 1.125 ms), 1.6875 ms for a 1 (bit time 2.25 ms).
- Then `repeats` repeat codes, each: mark 9 ms, space 2.25 ms, mark 562.5 µs.
- Messages are sent in order, each exactly once; nothing else is sent.

**Timing limits the judge checks.** The spec gives nominal values only; the judge
allows ±5 % of nominal on every duration below, plus one carrier period (26.3 µs) on
mark and space lengths, because a mark is a whole number of carrier cycles.
- Carrier: every period (rising edge to rising edge) inside a mark, except the first,
  38 kHz ±5 % (1250-1382 clocks); the LED is never on longer than one carrier period at a time.
  Duty 1/3 (data sheet) or 1/4 is the recommended duty; duty is not judged.
- A mark lasts from its first rising edge to one carrier period after its last rising
  edge. Each mark and space as listed above (9 ms, 4.5 ms, 2.25 ms, 562.5 µs,
  1.6875 ms), each ±(5 % + 26.3 µs). A low gap longer than 80 µs ends a mark.
- Frame cycle 108 ms (data sheet; SB-Projects rounds it to 110 ms): each repeat code
  starts 108 ms ±5 % after the start (first rising edge) of the frame or repeat code
  before it; each new frame starts at least 108 ms −5 % after the previous start.
- The number of marks on the wire must equal what the messages need.

**The other side.** None: no replies. (The receiver is a 38 kHz IR receiver.)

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
