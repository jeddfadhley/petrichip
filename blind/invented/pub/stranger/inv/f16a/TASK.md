# Task f16a: SEND the protocol "TESSERA-1"

This protocol was invented for this test after the chip was frozen. Its
spec ("The protocol", below) is the whole truth about it: nothing else
about it exists anywhere.

## Your job

Program Chronium to **send** this protocol: firmware that puts the host's
messages on the wires, with the spec's signalling, framing, checks and
timing.

## Chip and pins

- Chip clock 50 MHz. The judge records every pin on every clock.
- Wire k of the spec is chip pin k (`uio[k]`): wire 0 (LINE) on pin 0 (uio[0]). Drive them as
  outputs. No other pin is judged.
- The judged capture starts on the clock `setup()` returns (every wire must
  already show its idle level then) and ends 100,000 clocks (2 ms) after
  `finish()` (or the last `send()`) returns.

## Host

`handin.py` defines `async setup(bench)`, `async send(bench, msg)` and,
optionally, `async finish(bench)`.

- `setup(bench)`: load and start your firmware. It sees no message.
- `send(bench, msg)`: called once per message, in order. `msg` is one
  message in the JSON form of the spec's "Message" section. During
  `send()` every host write counts one word: at most ceil(payload bits /
  8) + 4 words per message (payload bits as the spec counts them).
  `finish()` may use 4. No writes to PIN_OUT, PIN_OE, PIN_SET, PIN_CLR,
  PIN_LATE or an engine's PINMAP or PINCFG in `send()` or `finish()`.
- The host gives the message's values only. The signalling (bits,
  symbols, their timing), framing and checks must come from the firmware;
  line coding, timing or checks computed on the host make the hand-in
  "pass with host help", which is not a pass.
- The whole run must end within 16,000,000 clocks.
- The bench API is in `sw/pemu/bench.py` and `sw/pemu/hostapi.py`.

## Judging

A test of 8 to 16 messages that you do not know, drawn over the spec's
whole range. Your capture passes only if two strict decoders of this spec,
written independently by two different people from the text below, both
decode exactly those messages, in order, and both report no error. It is
then rerun on the chip's RTL with every host access over SPI (about 220
clocks each), the pins compared with the model on every clock.

## The protocol

### TESSERA-1: one wire; prefix-coded bit groups, each sent as a (high width, low width) cell of a 3x2 grid

## Wires

Wire 0: LINE, idle 0. Only bit 0 of each sample is read; other bits are ignored.

## Message

JSON: `{"chan": C, "data": [D0, D1, ...]}`; C integer 0..15; data 0..14 integers, each 0..255
(may be empty). Keys exactly `chan`, `data`. Payload bits = 4 + 8 * len(data) (max 116).

## Signalling

Unit T = 1 us = 50 samples (50 MHz sampling). A run = maximal stretch of equal samples, length in
samples. A run of n samples has class k (k = 1..5) if 50k - (8+2k) <= n <= 50k + (8+2k), i.e.
k1: 40..60, k2: 88..112, k3: 136..164, k4: 184..216, k5: 232..268 (inclusive); otherwise no class.
Frame bits (each field MSB first): C (4 bits), L = len(data) (4 bits), D0..D(L-1) (8 bits each),
CRC-12 (12 bits). R = 20 + 8L bits. The sender cuts the bits, left to right, into codewords of this
prefix code; each codeword is sent as a high run of H units then a low run of G units:

| codeword | 00 | 01 | 10 | 110 | 1110 | 1111 |
|----------|----|----|----|-----|------|------|
| H (high) | 1T | 1T | 2T | 2T  | 3T   | 3T   |
| G (low)  | 1T | 2T | 1T | 2T  | 1T   | 2T   |

Padding: if the R bits end inside a codeword, the sender appends exactly one 0 bit (every
proper prefix of this code is completed by one 0). Otherwise nothing is appended.

## Framing

Frame = SYNC: high 5T, low 1T; then the symbols (high H, low G each); then END: high 4T; then
low. Between frames the line is low for at least 1000 samples (sender: nominal 1500 to 3000);
the capture starts low and ends with at least 1000 low samples.
CRC-12: 12-bit register, start 0x5A5. For each bit b of C, L, D0..D(L-1) in sent order (R-12
bits, padding not included): f = b XOR (reg bit 11); reg = (reg << 1) AND 0xFFF; if f: reg = reg
XOR 0x9A7. The final reg is sent MSB first. Examples: no bits -> 0x5A5; the 8 bits 00000000
(C=0, L=0) -> 0x656; bits 0011 0001 10100101 (C=3, data [165]) -> 0xA34.
Receiver, run by run, from the first run:
1. The first sample must be low (else error, stop). The last run of the capture must be low and
   at least 1000 samples long (else error: capture cut off).
2. Between frames (and at capture start) the receiver waits on a low run. The next high run
   must be class 5 (SYNC), and the low run after it class 1; otherwise error.
3. Then repeat: read a high run. Class 1..3: it is H; the following low run must be class 1 or 2
   (it is G) and gives the symbol (H, G). Class 4: END, the frame is complete. Any other high
   (or low) run is an error. If the capture's last run is reached inside a frame (before END
   has ended), error: capture cut off.
4. After END, the low run must be at least 1000 samples unless it is the capture's last run.
5. Frame duration: D = samples from the SYNC rising edge to the END falling edge (sum of those
   runs); N = 50 * (units of SYNC + all symbols + END, using nominal H, G, 5, 1, 4). Error if
   25 * |D - N| > N + 200 (integer arithmetic).
6. Bits = concatenation of the symbols' codewords. Error if fewer than 8 bits, if L > 14, if fewer
   than R bits, or if the symbols are not exactly what a sender produces from the first R bits
   (i.e. total bits must be R, or R+1 with the extra last bit 0 completing the last codeword).
7. Error if CRC-12 over the first R-12 bits differs from bits R-12..R-1. Else output the message.
A receiver may stop at the first error. Messages are output in capture order.

## Timing tolerance

RATE_TOL = 3 %: all durations together may be scaled by any factor in 0.97..1.03. Each edge may
additionally move by up to +-40 ns (2 samples). Receivers accept every run that falls in its class
window above (this covers rate, jitter and sampling); windows are the whole rule, in samples.

## Errors

The capture is valid only if none of these occurs: first sample not low; last run not low or
shorter than 1000 samples (cut off); a high run between frames that is not class 5; low after
SYNC not class 1; inside a frame a high run not class 1..4 or a low run not class 1..2; capture
ends inside a frame (cut off); low after END shorter than 1000 samples when another high follows;
frame duration rule broken; fewer than 8 bits; L > 14; fewer than R bits; padding not exactly as
the sender rule gives (wrong or extra symbols); CRC-12 mismatch.

## Example

Message `{"chan": 3, "data": [165]}`. Bits: 0011 0001 10100101 then CRC 0xA34 = 101000110100;
R = 28. Codewords: 00 110 00 110 10 01 01 10 10 00 110 10 00 (29 bits: one 0 pad bit).
Symbols (H,G): (1,1) (2,2) (1,1) (2,2) (2,1) (1,2) (1,2) (2,1) (2,1) (1,1) (2,2) (2,1) (1,1).
Edges at nominal timing, in us after the SYNC rise (^ rise, v fall); multiply by 50 for samples:
^0 v5 ^6 v7 ^8 v10 ^12 v13 ^14 v16 ^18 v20 ^21 v22 ^24 v25 ^27 v29 ^30 v32 ^33 v34 ^35 v37
^39 v41 ^42 v43 ^44 v48 (v48 = END falls; then low >= 1000 samples). N = 48 * 50 = 2400.
