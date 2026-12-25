# Task: DCF77 time-code transmitter on Chronium (Round 5)

**Protocol.** DCF77, the German long-wave time signal (77.5 kHz), as the demodulated
output of a DCF77 receiver. Public spec: https://www.ptb.de/cms/en/ptb/fachabteilungen/abt4/fb-44/ag-442/dissemination-of-legal-time/dcf77/dcf77-time-code.html
(PTB, "DCF77 time code": sections "Amplitude modulation" and "Time code"; also
Piester et al., PTB-Mitteilungen 119 (2009) No. 3). You have no network; the facts below are the ones the judge relies on.

**Your role.** The transmitter: you generate the second marks and the time code.
**Chip clock.** **1 kHz** (one clock = 1 ms), not 50 MHz: one DCF77 minute lasts 60 s, which at
50 MHz is 3e9 clocks, far over the 40,000,000-clock limit for one frame. 1 kHz is the lowest round
clock at which every DCF77 duration (1 s, 0.2 s, 0.1 s) is a whole number of clocks. Firmware timing must be right at this clock.

**Pins.** DATA on pin 8 = uo_out[0], driven only by the chip. DATA is **high while the carrier is
reduced** (a second mark) and **low at full carrier** (the usual receiver-module output).

**Settings fixed for this test.** Standard DCF77 coding, nothing to choose. No leap second is ever inserted.

**One message** is one minute of time code: a dict of ints
`special` 0-16383, `call` 0/1, `dst_announce` 0/1, `cest` 0/1, `leap_announce` 0/1,
`minute` 0-59, `hour` 0-23, `day` 1-31, `weekday` 1-7 (1 = Monday), `month` 1-12, `year` 0-99
(all plain binary integers; the dates are real calendar dates of 2000-2099). Example:
`{"special": 5, "call": 0, "dst_announce": 0, "cest": 1, "leap_announce": 0, "minute": 37, "hour": 14, "day": 29, "weekday": 4, "month": 2, "year": 24}`.
**Payload bits of one message:** 48 = 14 (special) + 4 (call, dst_announce, cest, leap_announce) +
6 + 5 + 5 + 3 + 4 + 7 (minute, hour, day, weekday, month, year at their binary widths): 10 host words.

**What one message must put on the wire** ([PTB-TC] Time code). Seconds 0-58 each carry one bit,
in this order: 0: always 0. 1-14: `special`, bit 0 of `special` in second 1 ... bit 13 in second 14.
15: `call`. 16: `dst_announce` (A1). 17: Z1 = `cest`. 18: Z2 = not `cest`. 19: `leap_announce` (A2).
20: always 1. 21-27: minute in BCD. 28: P1. 29-34: hour in BCD. 35: P2. 36-41: day in BCD.
42-44: weekday (binary). 45-49: month in BCD. 50-57: year in BCD. 58: P3.
Every BCD field goes **lowest weight first**: weights 1, 2, 4, 8, 10, 20, 40, 80 (as many as the
field has). P1, P2, P3 are **even** parity: each makes the count of ones even over bits 21-28,
29-35 and 36-58 (date incl. its parity bit). BCD coding and parity are done by the chip.
Second 59 has **no mark** (the minute marker).
Bit coding ([PTB-TC] Amplitude modulation): every second starts with a mark; DATA high 0.1 s
for 0, 0.2 s for 1, then low for the rest of the second.

**The recording, from reset.** DATA low (full carrier, no marks) for at least 3 s after reset.
Then one **lead-in mark** (it stands for second 58 of the minute before the first message;
0.1 s or 0.2 s, its value is not judged). The first message's second 0 mark starts exactly 2 s
after the lead-in mark starts (no mark in between). Messages follow back to back, as the real
signal does: each minute is 60 s, so second 0 of the next message starts 2 s after second 58 of
the one before. After the last message's second 58 mark, DATA stays low to the end.

**Timing limits the judge checks** ([PTB-TC] Amplitude modulation; the marks are derived from
the atomic clock, so the only tolerance is this trace's resolution, ±1 clock = ±1 ms):
- mark of a 0 bit: 100 ± 1 clocks high; of a 1 bit: 200 ± 1 clocks high;
- start of one mark to the start of the next: 1000 ± 1 clocks (seconds 0-58), and
  2000 ± 1 clocks across the minute marker (second 58 to the next second 0, and lead-in to the first second 0);
- the number of marks: exactly 1 + 59 per message; first mark no earlier than clock 3000.

**The other side.** None: the receiver only listens.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. finish() must return only after the last message's second 58 mark has ended.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
