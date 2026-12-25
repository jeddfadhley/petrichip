# Task: LFAST transmitter on Chronium (Round 5)

**Protocol.** LFAST (Low-latency Fast Asynchronous Serial Transmission), the physical
layer of NXP Zipwire and Infineon HSCT. Public spec: Infineon AURIX TC27x D-Step User's
Manual v2.2, chapter 20 "HSCT", 20.3 frame format (Figure 20-47, Tables 20-10, 20-11),
https://hitex.co.uk/fileadmin/uk-files/downloads/ShieldBuddy/tc27xD_um_v2.2.pdf; and
NXP AN5134 (Zipwire / LFAST), https://www.nxp.com/docs/en/application-note/AN5134.pdf.
You have no network; the facts below are the ones the judge relies on.

**Your role.** The LFAST transmitter (one direction, TX pair), sending data-channel frames.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** TXP on pin 8 = uo_out[0], logic level: high = 1, low = 0. Nothing else is judged.

**Settings fixed for this test.** Low-speed mode, 5 Mbit/s (UM ch. 20): one bit = 200 ns
= 10 clocks. NRZ, no line coding. Idle level of TXP is 0. Sleep bit always 0.

**One message.** A dict `{"ch": c, "cts": t, "data": [b0, b1, ...]}`:
`ch` 0..7 = logical data channel A..H; `cts` 0 or 1 = the header's CTS bit;
`data` = the payload bytes (ints 0..255), and their count is one of
1, 4, 8, 12, 16, 32, 36, 64. Example: `{"ch": 5, "cts": 1, "data": [0, 255, 18, 52]}`.
**Payload bits of one message:** 8 x len(data) + 3 (channel) + 1 (CTS).

**What one message must put on the wire.** One frame, bits back to back at the bit rate,
every field MSB first (UM 20.3, Figure 20-47):
1. Sync, 16 bits: 0xA84B (1010 1000 0100 1011).
2. Header, 8 bits: payload size code (3 bits), logical channel type (4 bits), CTS (1 bit).
   Size code (Table 20-10): 1 byte = 000, 4 = 001, 8 = 010, 12 = 011, 16 = 100,
   32 = 101, 64 = 110, 36 = 111. Channel type (Table 20-11): data channel A..H =
   0100..1011, i.e. 4 + ch.
3. Payload: data[0], data[1], ... each byte MSB first.
4. Sleep bit, 1 bit: 0 (no LVDS sleep request).
Then TXP stays at 0 (idle) until the next frame. TXP is 0 from the start of the trace,
and there are no edges on it except those of the frames, one frame per message, in order.

**Timing limits the judge checks.**
- Bit time 200 ns. Both LFAST ends run from one shared reference clock (UM ch. 20; AN5134),
  so there is no rate offset: every edge of a frame, measured from the frame's first
  (rising) sync edge, must lie within +-1 clock (0.1 bit) of a whole multiple of 10 clocks.
- Idle between frames: at least 10 bit times (100 clocks) at 0 from the end of one
  frame's sleep bit to the first edge of the next frame's sync. No maximum.
- The header (size, channel, CTS) and the sleep bit must match the message.

**The other side.** None. The receiver does not answer; no handshake, no flow control.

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
