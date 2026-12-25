# Task: AM230x single-bus sensor (AM2302 / DHT22) on Chronium (Round 5)

**Protocol.** Aosong AM2302 (AM230x / DHT22) single-bus humidity/temperature protocol.
Spec: Aosong "AM2302 Digital-output relative humidity & temperature sensor/module"
datasheet (https://www.aosong.com), sections "Single-bus communication", "Single-bus data
format", table "Single-bus signal characteristics" (same table: AM2320 datasheet, sec. 7).
You have no network; the facts below are the ones the judge relies on.

**Your role.** The SENSOR. A host microcontroller (a model in the test) asks for a
reading with a start signal; your chip answers with the message.

**Chip clock.** 50 MHz (one clock = 20 ns). Firmware timing must be right at this clock.

**Pins.** SDA on uio pin 0, open drain (the host drives it too; pulled up when nobody
pulls it low). Drive it only low or released, never actively high. Nothing else is used.

**Settings fixed for this test.** AM2302 format: 16-bit fields in units of 0.1.

**One message.** A dict `{"rh": int, "t": int}`: raw relative humidity in 0.1 %RH,
0..65535 (unsigned 16-bit field), and temperature in 0.1 degC, -32767..32767 (never
-0); both the sensor range (0..1000, -400..800) and the full field width occur.
Example: `{"rh": 652, "t": -101}` (65.2 %RH, -10.1 degC). Exactly 12 messages per run.
**Payload bits of one message:** 32 (16 humidity + 16 temperature).

**What one message must put on the wire** (datasheet, "Single-bus data format" and
"Single-bus communication"). Message k is the reply to the host's k-th start signal
(k = 0..11). After the host releases the line, the sensor: waits Tgo; pulls low Trel
(response); releases for Treh; sends 40 bits; then pulls low Ten and releases. Each bit
is a low of TLOW followed by a released (high) time of TH0 for a 0 or TH1 for a 1; the
high time of each bit ends with the next bit's low (the last one with the Ten low).
The 40 bits, most significant bit first: humidity (16 bits), temperature (16 bits:
bit 15 = 1 for negative, bits 14..0 = magnitude; e.g. -10.1 degC = 0x8065), check byte
= low 8 bits of the sum of the four data bytes. Example `{"rh": 652, "t": -101}`:
bytes 0x02 0x8C 0x80 0x65 0x73. The line idles high; the sensor never pulls it low
except in a reply, and not while the host holds the start low.

**Timing limits the judge checks** (datasheet table "Single-bus signal characteristics",
min..max, measured on the line from edge to edge):
- Tgo (host release to response low) 20..200 us; Trel (response low) 75..85 us;
  Treh (response high) 75..85 us; TLOW (low of every bit) 48..55 us;
  TH0 (high of a 0) 22..30 us; TH1 (high of a 1) 68..75 us; Ten (end low) 45..55 us.
- The host's start low must stay exactly as long as the host holds it (1 ms): your
  chip must not pull the line during it. No other low pulses anywhere in the run.
- Every one of the 12 starts gets exactly one complete reply.

**The other side.** The host model pulls SDA low for exactly 1 ms (Tbe, datasheet:
0.8..20 ms, typ 1 ms) starting at clock 500,000 + k x 500,000 (10 ms + k x 10 ms),
k = 0..11, counted from clock 0 of the run (before setup()), then releases it and only
listens. It sends exactly 12 starts. (The datasheet asks hosts to read at most every
2 s; this test reads every 10 ms to keep the run short.) A message must be ready in
the chip before its start; message k+1 must not disturb reply k.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. finish() must return only after reply 11 has ended (cap: 13,682,500 clocks).

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
