# AUD branch trace on PetriChip (feat-safe, 50 MHz)

## Claimed grade: pass

The net picks the output size (4/8/16/32 bits) by comparing each new address
with the previous one, which it stores itself. The host does no protocol work:
for each message it pushes the four address bytes, low byte first, once into
D0's TX FIFO and once into D3's. That is 8 host words, the limit
(ceil(32/8)+4). It writes nothing else in send(), and finish() writes nothing.
Both send() and finish() first poll (reads only) until the net is idle again:
place CS is marked and the D0 and D3 TX FIFOs are empty.

setup() loads the net and pushes 4 dummy bytes into D1's TX FIFO. The first
compare reads them, and their value does not matter (see "first message").

## Resources

- Places: 26 of 32. Rows: 40 of 40. Delayed rows: 4: the 1500-clock wait
  before each byte compare, the default "bits equal" row and the two
  "mismatch" rows. The other 36 undelayed rows fill the 16 immediate slots and
  20 timed slots.
- Counters: 4. n (bits per nibble, reload 4), c (size decision, reload 5),
  oc (bytes left to output, reload 3), fc (first-message flag, reload 1).
- Channels: all 4.
  - D0 = X: lsb, bridged. Drives AUDATA0/1. After each load it pushes the
    byte into D1's FIFO, which stores it as the "previous address".
  - D1 = OLD: msb. Holds the previous address for the compare.
  - D2 = Y: lsb. Drives AUDATA2/3. It is fed by D3's bridge.
  - D3 = NEW: msb, bridged. Holds the new address for the compare, and pushes
    each byte into D2's FIFO as Y's copy.
- Pins: AUDCK 8, AUDSYNC 9, AUDATA0-3 10-13 (as TASK.md). uio 0 (P) carries
  the loopback of the old bit for the compare. uio 7 is driven high: X and Y
  shift in ones from it.

## How it works

- **Clock.** Four places K0-K3 make a 4-clock loop. AUDCK falls at the K0 edge
  and rises at the K2 edge. Every row that changes AUDSYNC or AUDATA reads K0
  or K1, so those pins change only while AUDCK is low. The sequencing rows
  read K3.
- **Nibble cycle.** X sends bits 0 and 1 of the nibble at K0 and K1 (data plus
  shift). Y is two bits ahead and sends bits 2 and 3 at the same edges. The
  clock rows shift Y twice in every high phase. X shifts twice more in a low
  nibble cycle. In a high nibble cycle X loads the next byte at K2 and pushes
  it to storage at K3. Y loads at K1, in the same row as its last data bit,
  since a row's `data` uses the register's value from before the load.
- **Command.** Y has shifted in ones through the whole idle time, so in the
  command cycle `A3 data Y` gives the command's leading 1. The decode rows
  change only A1/A0 from the idle 0011.
- **Size decision.** D3 (new) and D1 (old) are compared msb first, one nibble
  per loop. Byte 0 compares only bits 7-4. Each bit is driven onto P and read
  back 3 clocks later with a pin guard, next to the data guard on D3.
  - A mismatch reloads c to 5. The end of each byte decrements c, and so does
    the start of the message.
  - The result is c = 0 for no difference, 1 for the last difference in bits
    7-4, 2 for byte 1, and 3 or 4 for bytes 2/3. A decrement chain maps this
    to the command 1000/1001/1010/1011, sets oc and sets ONE for the 4-bit
    case.
- **First message.** The mismatch rows need fc != 0, and fc is 0 until the
  first command has gone out. c starts at 0 after reset, so the first
  message's decrements wrap it to about 250, and the decode picks 32 bits.
- **After the address**, AUDSYNC goes high and AUDATA goes back to 0011, in
  one low phase (three rows). Then the drain cycles load and discard the bytes
  that were not output. X still pushes them into storage, so storage always
  holds the full previous address. When Y's FIFO is empty the token returns to
  CS and c is reloaded.

## pncheck (check_text, feat-safe)

    states 97080, dead markings 0, pin waits 0
    PASS 1-safety, pin-driver exclusion, counter-action exclusion,
         channel-action exclusion, deadlock freedom, home-state reachability

## How I checked the waveform

I wrote my own decoder from TASK.md, `.tmp/dec.py`. It works on the
`run_handin.py --trace` output and checks four things:

- From the first AUDCK rise to the end of the trace, AUDCK is high 2 clocks
  and low 2 clocks in every cycle.
- AUDSYNC and AUDATA never change in a clock where AUDCK is high.
- At each rising edge, with AUDSYNC high, AUDATA is 0011 or a command. AUDSYNC
  is low for exactly the command's 1/2/4/8 nibbles and at no other time.
- The decoded nibble lists equal the expected ones, worked out from the
  previous-address rule (the first message always 32 bits).

Runs:

- Random message sets (`.tmp/gen.py`, seeds 1-5, 40-61 messages, all four
  sizes present, starting with the TASK.md example 0xFFFF8A3C): all OK, host
  rule OK, 8 words per message.
- Edge cases, on `--core plain` (model.py itself): 0 repeated, 0xFFFFFFFF, a
  difference only in nibble 0, 1, 2, 3, 4 or 7, and a first message equal to
  the dummy bytes. All OK.

Each message takes about 8,700 clocks, mostly the four 1,500-clock waits.

## Hard, missing or unclear in the manual, and decisions I was unsure of

- **9.3, pncheck's loose model** lets an enabled immediate row stay unfired
  while the clock moves on. The manual says it explores "every behaviour and
  more" but not that it is interleaving. My first net failed 1-safety on LD
  for that reason. I fixed it with an inhibitor arc.
- **3.1 / 7.2: there is no "FIFO not empty" guard.** I used `load` (rule 6)
  against `empty` as the two exclusive branches at the end of each byte.
- **The design depends on host speed.** The net knows that all four D3 bytes
  have arrived only because it waits 1500 clocks before comparing byte 0. The
  host pushes them about 200 clocks apart (section 9.5 and the bench
  docstring), so they arrive in about 600 clocks.
- **Pin 7 driven high as a constant 1 for shift-in.** I chose to drive it,
  not rely on a pull-up (5.1), so it works without an external resistor.
- **The first message relies on counters being 0 after reset (6).** The bench
  resets before load. On a reused chip without a reset, the first message
  could come out shorter than 32 bits.
- **Pushing each address byte to two FIFOs (8 words).** I read this as
  "message fields as given, split into bytes as you like". No bit is coded,
  and the host does not choose anything.
- **Back to idle after every address.** I always go back to 0011 for at least
  one cycle, and never send a command straight after the last nibble. TASK.md
  allows both.
