# PWB-X: pulse-width bytes (practice)

Made up by the organiser to test this harness. It is the first part's practice
protocol, PWB, in the form of an invented one. All times are in samples of 20 ns.

## Wires

Wire 0: DATA, idle 0 (low).

## Message

A JSON list of 1 to 16 integers, each 0..255. Payload bits = 8 x the list's length.

## Signalling and framing

A frame is a start pulse (high 2000), then each byte's 8 bits, most significant
first: a 0 is high 500, a 1 is high 1000. Every high pulse is followed by low
500 before the next pulse of the same frame. After the last bit the line stays
low for at least 7500 before the next frame or the end of the capture.

## Timing tolerance

A receiver accepts: start 1750..2250; a 0 400..600; a 1 900..1100; low inside a
frame 400..600; low between frames 7500 or more. RATE_TOL = 3 %.

## Errors

Any other high or low length, a frame whose bit count is not 8 to 128 in steps
of 8, a pulse where a start is due or the reverse, a capture that begins high
or ends high, or ends less than 7500 after the last pulse.
