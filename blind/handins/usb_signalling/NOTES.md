# USB low-speed signalling (device -> host) on PetriChip feat-safe

## Grade claimed: **pass**

The net makes every bit on the wire and all of its timing: SYNC, the PID
check nibble, the data bits, CRC16, NRZI, bit stuffing (including a stuff bit
just before EOP), EOP and the J idle gaps. The host only passes the message's
fields. Per message it writes:

- `COUNTER nb` reload = number of data bytes (1 word). This is the length of
  the `data` list, not protocol work, and it is the only way a net can count
  bytes.
- `D0_FIFO` <- the PID code (low nibble, as given), then the data bytes
  (1 + n words, using burst writes to the stream port).

That is n + 2 words against the limit of n + 5. finish() writes nothing.
Reads (MARK, D0_CFG, COUNTER nb) are used to wait until the previous packet
is done and to know how much room the FIFO has. The net decides "data packet
(with CRC)" or "handshake (no CRC)" from PID bit 0 (Table 8-1: DATA0/DATA1
end in 11, ACK/NAK/STALL in 10).

## Resources (net `usb_ls_tx.pn`)

| Item | Used | feat-safe |
|---|---|---|
| Places | 27 | 32 |
| Rows | 39 | 40 |
| Delayed rows | 12 (slots 0-11) | 24 |
| Undelayed rows | 27 (16 immediate slots, 11 spill into timed slots 12-22) | |
| Counters | 6 (ones, cs, cn, bc, nb, cc) | 8 |
| Channels | 4: DATA (ch0, bridge), LO (ch1), HI (ch2, bridge), CP (ch3) | 4 |
| Pins | 8 = D+, 9 = D-; 0 = FB and 1 = XF (internal feedback bits, driven push-pull and read back); 2 = undriven fill input | |

Bit time is 33 clocks (1.5152 Mb/s, +1.0 %, inside 1.4775-1.5225). EOP SE0 is
66 clocks (1.32 us). There are at least 68 clocks of J before every SOP, and
before the first one.

### How it works
- **Line thread** (`TK`, `SLOT`): a slot every 33 clocks. At a slot: if
  `ones == 0` it sends a stuffed 0 (toggles D+ and D-); else it takes `B0`
  (toggle), `B1` (no change, `dec ones`) or `BE` (SE0, then J after 66 clocks)
  and gives `NEXT` back to the source. A 0 reloads `ones` to 6.
- **Source thread**: SYNC (7 x B0, B1); PID nibble from DATA; the PID byte is
  copied to LO through DATA's bridge, and the check nibble is sent from LO
  with inverted polarity. Then the data bytes (`nb` from the host, `bc` per
  byte), then 16 CRC bits (`cc`), then `BE`.
- **CRC16** is the reflected Galois register (0xA001) kept bit-serially:
  - LO holds CRC bits 0-7, stored inverted.
  - HI is the pure history of the feedback bits: bit 15 is filled with fb.
  - Pin FB holds the last fb, which is also the correction for bit 0.
  - The x^13 tap is applied on the HI -> LO hop. There the needed fb(t-6) is
    HI's bit 2, read from CP: a copy of HI (bridge push, then load) shifted
    twice.
  - XORs are pin toggles. fb = d ^ b0 is computed by toggling FB, and the
    bit entering LO by toggling XF.
  - The CRC bits are sent by running the same step with fb forced to 0 and
    sending ~b0.
  - The preset (register 0xFFFF) is LO = 0x00 (it is left so after the check
    nibble) and HI = 0xCC. HI is filled by a small loop (`IA`/`IB`) during
    SYNC/PID that shifts in 0,0,1,1,... and stops in the phase where FB = 0.

## pncheck (check_text(text, PRESETS["feat-safe"]))

The shipped net:

    states 5811, dead markings 0, pin waits 474
    PASS 1-safety, pin-driver exclusion, counter-action exclusion,
         channel-action exclusion, deadlock freedom,
         home-state reachability (home {SE0})

In the shipped net, `nb` has reload 0 until the host writes it, so pncheck
does not explore the data-byte loop. I checked a copy with `nb reload 8`: 30085
states, every check PASS.

## How I checked the waveform

I wrote a decoder of my own (`.tmp/decode.py`, not part of the hand-in), from
TASK.md and what I know of USB 2.0 chapters 7 and 8. It reads the
`run_handin.py --trace` file and does this for each packet:
- J/K/SE0/SE1 states, from SOP to EOP;
- a least-squares bit period over the J/K transitions;
- the rate check and TUDJ1/TUDJ2;
- the bit count and TLDEOP, and the TLEOPT SE0 length;
- J before each SOP (at least 2 bit times) and SE0 followed by J;
- NRZI decode and unstuffing, checking that each stuff bit is a 0 and that
  it is present before EOP;
- a comparison with SYNC, PID | ~PID << 4, the data and CRC-16/USB from a
  reference CRC (it gives 0xB4C8 on "123456789").

Runs, all "ALL OK" with host rule OK:
- 34 messages × 5 seeds. They include ZLP DATA0, 8 x 0xFF (most stuffing),
  8 x 0x00 (fastest byte use), `{0xB,[0x12,0xFF,0x00]}`, 0x7E/0xFC/0x3F
  (stuff bits across byte boundaries) and every handshake.
- 300 random messages (704k clocks, about 2.2k clocks per message).
- 9 messages on `--core plain` (sw/petri/model.py itself).

With the model I also confirmed that every slot inside a packet is exactly 33
clocks apart and that the byte-load row never waits for the FIFO. The next
byte is always already queued, so the host is at least one byte time ahead.

## Hard, missing or unclear in the manual, and decisions

- **Row budget is the whole problem** (sections 1 and 13: "no checksums").
  CRC16 fits only because of four things:
  - pin toggles used as XOR;
  - the "guard reads the old end bit, shift at the same edge" rule (3.1, 3.5);
  - `push` in the bridge (7.3) to copy a shift register;
  - an INIT loop with no counter.
  39 of 40 rows are used.
- 3.1/3.5: the manual does not say outright that a row may test `CH bit1`
  and `shift CH` at the same edge and see the old bit. I inferred it from
  the `PIN data CH, shift CH` rule, and the model confirms it.
- 4 rule 7 and 5.2: the read-back latency of pins 0-7 (driven at edge k, seen
  at k+3) matters for every fill pin and for the `FB high/low` guards. I used
  `after 2` on rows that read a pin changed one hop earlier. That way the
  first edge the row can fire at already sees the new level.
- 9.3: pncheck treats a counter with reload 0 as fixed, so the loop the host
  enables at run time is not explored. See above for the variant I checked.
- 9.5: burst writes to `D0_FIFO` (one word per byte) are about 128 clocks a
  byte, against about 208 for single writes. That speed is what keeps 8-byte
  packets fed with a 4-byte FIFO. The manual mentions stream ports, but not
  this consequence.
- Decided: pins 0-2 (uio) carry internal CRC bits and toggle during packets. I
  assumed the judge looks only at D+/D- (pins 8, 9), as TASK.md says.
- Decided: 33 clocks per bit (1.0 % fast, zero jitter) rather than a 33/33/34
  pattern for exactly 1.5 Mb/s. Both are within the limits.
- Decided: pins start low after reset (SE0-looking) until load() writes J.
  TASK.md allows the reset level before the net first drives J.
- Decided: PID bit 0 selects CRC/no-CRC. A PID outside the five in TASK.md
  would still get a correct check nibble, but data/handshake is chosen by bit 0.
