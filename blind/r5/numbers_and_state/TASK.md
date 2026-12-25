# Task: 6-bit synchronous parallel word bus transmitter on Chronium (Round 5)

**Protocol.** A synchronous parallel bus of signed numbers: one clock line,
six data lines, each word a 6-bit two's complement integer (bit 5 weight
-32), latched on the rising clock edge. No standards body defines it; the
receiver is a 74HC574 positive-edge D register (NXP/Nexperia "74HC574;
74HCT574" datasheet, "Dynamic characteristics", VCC 4.5 V, -40..+85 C).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The transmitter (bus source). The chip drives every line.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** CLK on 8 = uo_out[0]. Data D0 (least significant bit) on
9 = uo_out[1], D1 on 10, D2 on 11, D3 on 12, D4 on 13, D5 (sign bit) on
14 = uo_out[6]. Push-pull outputs; nothing else drives them. uio pins unused.

**Settings fixed for this test.** Word width 6 bits; two's complement
(-32 .. 31); D0 = LSB; data latched on the rising edge of CLK; CLK idles
low; one rising edge per word (the clock runs only while words are sent).

**One message.** A Python list of 1 to 16 ints, each in -32..31: one
record of bus words, in order. Example: `[-32, 31, 31, 0, -1, 7]`.
Words may repeat; a repeated word is still one word (one edge) each time.
**Payload bits of one message:** 6 x number of words.

**What one message must put on the wire.**
- Idle: from the first recorded clock until the first word, CLK low and
  D5..D0 = 0 (pins 8-14 come out of reset low; keep them so).
- For each word of the message, in list order: put the word's 6-bit two's
  complement pattern on D5..D0, then give exactly one CLK rising edge
  (CLK low -> high), then bring CLK low again. The receiver latches
  D5..D0 at that rising edge.
- End of record: after the last word of every message, send one more word,
  the value 0, the same way (one rising edge with D5..D0 = 0). The bus
  then rests at 0 with CLK low until the next message.
- No other rising edges on CLK, ever. Any time between words and between
  messages is allowed (no maximum); data changes must respect setup/hold.

**Timing limits the judge checks** (74HC574, Dynamic characteristics,
-40 to +85 C, VCC 4.5 V; at 20 ns per clock):
- Set-up time Dn to CP, tsu >= 15 ns: D5..D0 must not change on the clock
  of a CLK rising edge; they must already hold the word one clock earlier.
- Hold time Dn to CP, th >= 5 ns: D5..D0 may change no earlier than one
  clock after the rising edge.
- Maximum clock frequency fmax = 24 MHz: CLK rising edges at least
  41.7 ns apart, i.e. at least 3 chip clocks from rising edge to rising edge.
- Clock pulse width tW >= 20 ns high and low (one chip clock; always met).
- The words latched at the CLK rising edges, in order, must be exactly every
  message's words, each followed by the end-of-record 0.

**The other side.** None. The receiver only listens; it never replies.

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
