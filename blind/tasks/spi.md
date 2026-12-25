# Task: SPI controller (transmitter) on PetriChip (Round 5)

**Protocol.** Serial Peripheral Interface (SPI). Public spec: Motorola/Freescale
(NXP) "SPI Block Guide V03.06" (S12SPIV3/D),
https://www.nxp.com/docs/en/reference-manual/S12SPIV3.pdf, sections 4.4
(Transmission Formats: 4.4.1 clock phase and polarity, 4.4.2 CPHA = 0 format
and its timing figure) and 4.5 (baud rate); HCS12 data sheets, "SPI Master
Mode Timing". You have no network; the facts below are the ones the judge relies on.

**Your role.** The SPI controller (master). You drive SCK, MOSI and CS#. No MISO; nothing is read back.

**Chip clock.** 50 MHz (one clock = 20 ns). Net timing must be right at this clock.

**Pins.** SCK on pin 8 = uo_out[0]; MOSI on pin 9 = uo_out[1]; CS# (chip
select, active low) on pin 10 = uo_out[2]. All three are push-pull outputs.

**Settings fixed for this test.** Mode 0: CPOL = 0 (SCK idles low), CPHA = 0
(4.4.1). 8-bit words, most significant bit first. CS# active low. SCK
frequency at most 1 MHz (the peripheral's maximum; 1 MHz is the intended rate).

**One message.** `send(bench, msg)` receives a Python list of 1 to 260 ints,
each 0..255: the bytes of one transfer, in order. Example: `[0x9F, 0x00, 0x00, 0x00]`.
**Payload bits of one message:** 8 x the number of bytes.

**What one message must put on the wire.** One transfer (4.4.2): CS# goes low,
then every byte of the message in order, each as 8 SCK cycles, MSB first,
then CS# goes high. CS# stays low through the whole message (no release
between bytes) and is high between messages. With CPHA = 0 the first bit
must be on MOSI before the first SCK edge; the peripheral samples MOSI on
every rising (leading) SCK edge; the controller changes MOSI only after a
falling (trailing) edge. Exactly 8 x N rising SCK edges while CS# is low.
SCK is low whenever CS# changes. CS# must be high on every recorded clock
outside a message, from the first one (see the chip manual, manual.md
section 5.3, on the level of uo_out pins at power-up); an extra CS# low
pulse is an extra (empty) transfer and fails. MOSI is free while CS# is high.

**Timing limits the judge checks** (all while CS# is low unless stated):
- SCK high time >= 500 ns and SCK low time >= 500 ns (f_SCK <= 1 MHz, 4.5;
  data sheet SCK high/low time = 1/2 t_SCK).
- Lead time t_L: CS# falling edge to the first SCK edge >= 500 ns (1/2 t_SCK,
  4.4.2 figure; data sheet enable lead time).
- Trail time t_T: last SCK (falling) edge to CS# rising edge >= 500 ns
  (1/2 t_SCK, 4.4.2 figure; data sheet enable lag time).
- Idle time t_I: CS# high between two transfers >= 500 ns (4.4.2 figure).
- MOSI setup: MOSI unchanged for >= 250 ns (13 clocks) before each rising
  SCK edge. MOSI hold: MOSI does not change while SCK is high (a change on
  the same clock as the falling edge is fine) (4.4.2).
- SCK low at the clock CS# falls and at the clock CS# rises (CPOL = 0, 4.4.1).
Slower SCK is legal SPI, but the whole run must fit the judge's clock cap
(well above the 1 MHz wire time plus host overhead).

**The other side.** None. A peripheral listens; it drives nothing the judge records.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
your net, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by your net.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
