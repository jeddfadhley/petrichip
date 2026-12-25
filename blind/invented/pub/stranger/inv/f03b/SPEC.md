# TESSERA: one wire, fixed 4 us symbol period, each symbol a low pulse of one of 4 widths

All times are in samples of 20 ns (50 MHz); "run" = maximal stretch of equal level on the wire.

## Wires

Wire 0: LINE, idle 1 (high). Push-pull, sender to receiver. One wire only.

## Message

A message is a JSON object `{"ch": C, "vals": [V1, ..., Vk]}` with exactly these two keys:
C = channel 0..15, k = 1..9 values, each Vi 0..4095. Example `{"ch": 5, "vals": [1234]}`.
Payload bits = 4 + 12 x k. A capture decodes to a JSON list of messages in the order sent;
an idle capture decodes to `[]`.

## Signalling

Symbols are base-4 digits 0..3. Each symbol occupies one PERIOD of 200 (4.0 us): it starts
with a falling edge, stays low for LOW(s), then high for 200 - LOW(s) (the "fill") until the
falling edge of the next symbol. LOW(0) = 40 (0.8 us), LOW(1) = 80 (1.6 us),
LOW(2) = 120 (2.4 us), LOW(3) = 160 (3.2 us). The value is carried by the LOW width only.
Symbol sequence of a frame, in order: C as 2 digits (most significant first), then each Vi
as 6 digits (most significant first, Vi = sum d_j x 4^(5-j)), then the 2 check digits.
After the last symbol's low pulse the line rises and stays high for at least GAP.

## Framing

Frame: START = low 400 (8.0 us) then high 100 (2.0 us); then the symbols; then GAP.
GAP = high run after a frame, sender minimum 800 (16 us), nominal 1000; idle (high, any
length) before the first frame and after the last. Number of symbols n = 2 + 6k + 2.
Check: number the symbols before the check s_0, s_1, ..., s_(n-3) (s_0 = first digit of C).
K = (sum over i of (2i + 1) x s_i) mod 16. Check digits: K div 4, then K mod 4.
Worked example: C = 5 -> 1,1; V1 = 1234 = 0x4D2 -> 1,0,3,1,0,2. Weighted terms
1x1 + 3x1 + 5x1 + 7x0 + 9x3 + 11x1 + 13x0 + 15x2 = 77; K = 77 mod 16 = 13 -> digits 3, 1.

## Timing tolerance

Sender: RATE_TOL = 3 % (all durations together), plus up to +-40 ns (2 samples) jitter per edge.
A receiver classifies runs by length n in samples with these inclusive windows, and must use
exactly these (they are the definition of "inside tolerance"):
- symbol low run: s=0: 33..47; s=1: 72..88; s=2: 111..129; s=3: 150..170
- symbol period (low run + the high run right after it, when that high run is < 600): 186..214
- START low: 372..428; START high (the high run right after START low): 88..112
- frame end: the high run right after a symbol's low run is >= 600 (no period check then)

## Errors

Decode the runs of the capture in order. Any error makes the whole capture invalid; a
receiver may stop at the first one (what it returns as messages then does not matter).
Empty capture: no messages, no error. First run low: error. The first run (high) is idle of
any length. Then repeat, state IDLE:
1. No more runs: done (valid if no error so far).
2. The next run is low. Error if it is the last run of the capture (cut off) or its length
   is outside START low 372..428. The following high run: error if it is the last run of
   the capture (cut off) or outside 88..112.
3. Repeat, state FRAME: the next run is low (L). Error if there is no run left, or L is the
   last run of the capture (cut off), or L is in none of the four symbol windows (this
   includes a START-length low inside a frame); else append its symbol. Let H be the high
   run after L. If H >= 600: the frame ends, go to 4. Otherwise error if L + H is outside
   186..214; else continue 3 with the run after H (error, cut off, if there is none).
4. With n symbols: error unless n is one of 10, 16, 22, ..., 58 ((n - 4) divisible by 6,
   1 <= k <= 9). Error if the last two digits differ from K div 4, K mod 4 computed over
   the first n - 2. Otherwise the message is C (digits 1-2) and the k values (6 digits
   each). Back to IDLE (step 1) with the run after H.
A capture that ends with a high run shorter than 600 right after a symbol is cut off.

## Example

`{"ch": 5, "vals": [1234]}`: symbols 1,1 | 1,0,3,1,0,2 | 3,1. Nominal signal; t in samples
from the START falling edge; each row is one run.

| t    | level | length | meaning       |   | t    | level | length | meaning        |
|------|-------|--------|---------------|---|------|-------|--------|----------------|
| 0    | low   | 400    | START low     |   | 1300 | low   | 160    | s=3 (V1)       |
| 400  | high  | 100    | START high    |   | 1460 | high  | 40     | fill           |
| 500  | low   | 80     | s=1 (C)       |   | 1500 | low   | 80     | s=1 (V1)       |
| 580  | high  | 120    | fill          |   | 1580 | high  | 120    | fill           |
| 700  | low   | 80     | s=1 (C)       |   | 1700 | low   | 40     | s=0 (V1)       |
| 780  | high  | 120    | fill          |   | 1740 | high  | 160    | fill           |
| 900  | low   | 80     | s=1 (V1)      |   | 1900 | low   | 120    | s=2 (V1)       |
| 980  | high  | 120    | fill          |   | 2020 | high  | 80     | fill           |
| 1100 | low   | 40     | s=0 (V1)      |   | 2100 | low   | 160    | s=3 (check)    |
| 1140 | high  | 160    | fill          |   | 2260 | high  | 40     | fill           |
|      |       |        |               |   | 2300 | low   | 80     | s=1 (check)    |
|      |       |        |               |   | 2380 | high  | >=800  | GAP / idle     |
