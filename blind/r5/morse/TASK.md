# Task: Morse code transmitter on Chronium (Round 5)

**Protocol.** International Morse code, keyed on one line (on/off, no tone).
Public spec: https://www.itu.int/rec/R-REC-M.1677-1-200910-I/en (Recommendation
ITU-R M.1677-1 (10/2009), Part I: §1.1 signals, §2 spacing and length). Speed by
the standard word "PARIS" (50 units per word), the usual way to state words per
minute. You have no network; the facts below are the ones the judge relies on.

**Your role.** The sending station (the key / keyer).

**Chip clock.** 10 kHz (one clock = 100 µs); firmware timing must be right at this clock.
(At 50 MHz the shortest test message, at least 1.02 s, would take over 40,000,000
clocks; 10 kHz is the lowest decade clock where host words still come far faster than signals.)

**Pins.** Keying line on pin 8 = uo_out[0]. High = key down (tone on), low =
key up. The line idles low, from reset until the first message.

**Settings fixed for this test.** 20 words per minute (PARIS): one unit (the length
of a dot) = 1.2 s / 20 = 60 ms = 600 clocks. No Farnsworth spacing.

**One message.** A Python `str`: one or more words separated by single spaces
(no leading/trailing spaces), at least 5 characters besides spaces. Characters:
lowercase `a`-`z`, `é` (U+00E9), `0`-`9` and `. , : ? ' - / ( ) " = + @`
(ASCII apostrophe and double quote). Example: `"cq 73 r5/tx?"`.
**Payload bits of one message:** 8 x len(msg) (every character, spaces included).

**What one message must put on the wire.** Each character as its signal
(§1.1.1 letters, §1.1.2 figures, §1.1.3 punctuation; dot `.`, dash `-`):

    a .-    b -...  c -.-.  d -..   e .     é ..-.. f ..-.  g --.   h ....
    i ..    j .---  k -.-   l .-..  m --    n -.    o ---   p .--.  q --.-
    r .-.   s ...   t -     u ..-   v ...-  w .--   x -..-  y -.--  z --..
    1 .---- 2 ..--- 3 ...-- 4 ....- 5 ..... 6 -.... 7 --... 8 ---.. 9 ----.
    0 -----   . .-.-.-   , --..--   : ---...   ? ..--..   ' .----.
    - -....-  / -..-.    ( -.--.    ) -.--.-   " .-..-.   = -...-
    + .-.-.   @ .--.-.

Lengths (§2): a dot is 1 unit key down; a dash is 3 units (§2.1). Key up for 1 unit
between the signals of one character (§2.2), 3 units between characters of a word
(§2.3), 7 units between words (§2.4). The messages are one continuous
transmission in the order given: the last word of a message and the first word
of the next are one word space (7 units) apart. No other signals (no starting
signal, no end-of-work signal) are sent. After the last message the line stays low.

**Timing limits the judge checks.** Every key-down and key-up interval from the first
dot or dash to the last must be its nominal length above within ±5 % of that length:
dot 600 ±30, dash 1800 ±90, element space 600 ±30, letter space 1800 ±90,
word space (also between messages) 4200 ±210 clocks (§2.1-§2.4 at 20 WPM).
The line must be low when recording starts; idle before the first message may be any length.

**The other side.** None: a listener only. Nothing replies.

**Host.** Your handin.py defines `async def setup(bench)` (load and start
firmware, set idle pin levels; it does not see the messages), `async def
send(bench, msg)` (called once per message, in order) and optionally `async
def finish(bench)` (return when the last message is on the wire). In send()
the host may write at most ceil(payload bits / 8) + 4 words to the chip per
message, and finish() at most 4; reads are free. Host words carry the
message's fields as given (split into bytes or words as you like): no line
coding, bit timing, checksums or other protocol work on the host, and no
writes to pin registers or pin configuration after setup(). Pins move only
by firmware. Here: the host sends the characters (their character codes), never
dot/dash patterns or lengths; the character-to-signal table lives on the chip.

**Judging.** The hidden test draws the messages, runs your hand-in on the
reference model at this clock, records every pin on every clock, and checks
the recording with an independent decoder of this protocol and the limits
above. It then reruns the same hand-in on the chip's RTL. You get one
hand-in; there is no second.
