# Qi packet transmitter (PR -> PT) on PetriChip, feat-safe

## Grade claimed: pass

The host only pushes the message bytes (header, then the N message bytes) as
given, one host word per byte, into D0's TX FIFO. That is len(msg) words per
message (limit len(msg)+4). finish() writes nothing. The net produces all the
signalling:

- the 12-bit preamble
- the start, parity and stop bits
- the odd parity
- the XOR checksum
- the differential bi-phase timing
- the closing transition
- the 60,000-clock quiet gap

## Resources

- **Places:** 18 of 32.
  - Timing thread: Q1, IDLE, I2, TA, MIDp, ADV, WAIT2, FIN.
  - Sequencer: S_PRE, S_DATA, S_STOP, S_NEXT.
  - Helpers: C1, C0, X, K1, K2, CSM.
- **Rows:** 24 of 40.
  - **Delayed:** 5. They are WAIT2->TA, TA->MIDp, X->WAIT2, FIN->Q1 and Q1->IDLE.
  - Undelayed: 19. 16 sit in the immediate slots and 3 spill into timed slots 5-7. Correctness does not depend on priority: every pair of rows sharing an IN place has guards that exclude each other (bit1/bit0, `!= 0`/`== 0`, high/low, CSM/not CSM, byte/empty).
- **Counters:** 2.
  - p (reload 11): preamble bits after the first.
  - n (reload 8): data bits.
- **Channels:** 2.
  - D0 (lsb): the bytes to send.
  - D1 (lsb, `in P`, `bridge`): the running checksum.
- **Pins:**
  - Pin 8 is the Qi line. Only W toggles move it.
  - Internal state on pins 0-2 (uio):
    - P = 0: the next checksum bit.
    - V = 1: the value of the bit now on the wire.
    - Q = 2: the running odd parity.

## How it works

- **Timing thread.** A bit starts with `W toggle` (I2->TA, or WAIT2->TA). After half a bit, MIDp->ADV toggles again if V is high.
- **Sequencer.** At ADV, in the middle of each bit, the sequencer sets up the next bit:
  - It sets V.
  - For a data bit, it sets V from D0's end bit and shifts D0, toggles Q on a one, and drives P = D1 bit xor D0 bit. Then `shift D1` samples P.
  - D1 rotates through 8 shifts per byte, so after each byte it holds the XOR of all bytes so far.
- **End of the message.** After a stop bit, if D0's FIFO is empty and the checksum is not yet sent:
  1. `push D1` writes the checksum into D0's FIFO through the bridge.
  2. It is sent like any other byte. That also XORs D1 with itself, so D1 is 0 again for the next packet.
  3. CSM marks that the checksum is going out. After its stop bit, FIN makes the closing toggle half a bit later.
  4. Q1 waits 60,000 clocks before IDLE can take the next header.

## pncheck (check_text, feat-safe)

189 states, 0 dead markings, 71 pin waits. PASS on all of these:

- 1-safety
- pin-driver exclusion
- counter-action exclusion
- channel-action exclusion
- deadlock freedom
- home {Q1}

## How I checked the waveform

I wrote my own decoder (.tmp/decode.py) from TASK.md. It reads pin 8 from the `--trace` file and checks, for every packet:

- the bit and half-bit durations
- the preamble count (11..25)
- the start, stop and odd-parity bits
- that the bytes are the message plus the XOR checksum
- the quiet of at least 50,000 clocks before each packet, counted from the start of the recording for the first one

Runs:

| Test | Core | Result |
|---|---|---|
| 8 messages: [0x03,0xF6], 28 bytes of 0xFF, [0,0], 28 random bytes, random ones | fast | all OK, 31.1 M clocks |
| 40 random messages | fast | all OK |
| 2 messages | plain (model.py) | all OK |

Measured:

- **Bits:** 25,000..25,009 clocks. Limit 24,039..26,041.
- **Halves:** 12,500..12,509 clocks. Limit 12,020..13,020.
- **Quiet:** 60,002 clocks.
- **First preamble edge:** clock 109,341. There is no setup edge, because of start_high.
- **End:** the trace's last change is the closing transition, and the 100,000-clock tail follows it.
- **Host rule:** OK every time.

## Hard, unclear, or decided

- **Checksum.** The manual says there are no checksums (section 13), so I built the XOR from pins 0-7 read back by `shift` (sections 3.5 and 4, rule 6). The D1 shift waits 8 clocks after P is set, well past the 3-edge read-back.
- **Message end.** The net finds it with `D0 empty` (section 7.2 warns this cannot tell the end of a message from a late host). I chose it so the host sends no length word, which might count as protocol work. In exchange, the host keeps the FIFO topped up: it polls STATUS every 2,000 clocks, and a byte leaves only every 275,000 clocks. send() waits for the checksum to be queued (CSM or FIN marked) before it returns. At its start it waits for the previous packet's CSM/FIN to clear, so a new header can never get ahead of the previous checksum. The first version had exactly that bug, found by my decoder.
- **Preamble.** I chose 12 bits, not 11, as a one-bit margin in case a decoder loses the first one.
- **Time budget.** About 25,000 x (12 + 11(L+1)) + 60,000 clocks for a message of L bytes. The longest message (28 bytes) is about 8.4 M clocks, so 94 M clocks hold about 11 of the longest messages. If the hidden test asks for more than that, no transmitter at 2 kHz could meet it.
- **Slot order (section 8.6).** With more than 16 undelayed rows, the extra rows silently take timed slots. My net does not depend on priority, so I left them unpinned.
- **Unused pins.** Pins 0-2 toggle as internal state. TASK.md only constrains pin 8.
