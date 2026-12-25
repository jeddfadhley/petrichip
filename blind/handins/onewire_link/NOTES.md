# onewire_link: 1-Wire bus master (writes), PetriChip feat-safe

## Claimed grade: pass

The host only pushes the message bytes, unchanged, into D0's TX FIFO (one
word per byte, so it uses `len(msg)` words against a limit of `len(msg) + 4`;
finish() writes nothing). The host computes nothing. The net makes every
edge: the reset, the presence wait, and every write slot, LSB first.

Message boundaries: send() first waits until the net is back in `IDLE` and
D0's FIFO is empty. It checks this with free reads of `MARK` and `D0_CFG`, and
only then pushes the bytes. The net ends a message when the FIFO is empty at
the end of a byte (`BYTE -> IDLE when D0 empty`). Bytes of two messages can
therefore never merge, and no length word is needed. The host keeps up with
no trouble: one byte on the wire is 8 x 75 us = 30,000 clocks, and one host
access is about 200 clocks. finish() waits the same way, so the last slot is
complete before the run's tail starts.

## Resources (feat-safe)
- Places: 7 of 32 (IDLE, RST, PRES, SLOT, MID, REL, BYTE)
- Rows: 9 of 40. Delayed rows: 6 of 24. Immediate rows: 3.
- Counters: 1 (n, the bit count, reload 8)
- Channels: 1 (D0, lsb, used only for TX)
- Pins: uio pin 0 (engine pin 0), declared `z`. It is only ever `low`,
  `release` or `od D0`, so it never drives high.

## Timing (50 MHz, constants in onewire.pn)
| Item | Value | Limit |
|---|---|---|
| reset low | 600 us (30,000 clk) | 480..960 |
| reset release to first slot fall | 560 us | >= 481 |
| write-1 low | 6 us | 1..<15 |
| write-0 low | 65 us | 60..<120 |
| slot, fall to fall | 75 us | >= 61 |
| released time between lows | >= 10 us | >= 1 |

A worst-case run (12 messages, 237-240 bytes) takes about 7.9 M clocks,
against a limit of 27.3 M.

## pncheck (check_text, PRESETS["feat-safe"])
states 28, dead markings 0, pin waits 2. Every check passes: 1-safety,
pin-driver exclusion, counter-action exclusion, channel-action exclusion,
deadlock freedom, and home state {ow.IDLE}.

## How I checked the waveform
- `.tmp/check.py` runs handin.py through `kit/blindkit.run`, the judge's code
  path with the same host-word guard. It runs on the fast core with a slave
  model on pin 0: the slave pulls low for 120 us, 30 us after a low of 400 us
  or more is released. It records pin 0 on every clock. An independent decoder
  then:
  - finds resets and presence pulses,
  - classifies each low as write-1 or write-0 with TASK.md's limits,
  - checks the reset length, reset-to-first-slot time, slot period and
    recovery, and that the line is high at the start and end,
  - rebuilds the bytes LSB first and compares them with the messages.

  It was run on the TASK.md example plus edge cases (1-byte messages,
  36 x 0xFF, 36 x 0x00) and on 5 random 12-message sets of up to
  237 bytes. All decoded exactly, with no limit violation and the host rule
  OK.
- A run-length histogram of the wire showed exactly 30000/300/3250 clk lows,
  presence 1501 clk after the release, and a first slot 28000 clk after the
  release.
- `kit/run_handin.py ... --preset feat-safe --trace` gave host rule OK, with
  each send() at len(msg) words. On a short set the plain core (model.py)
  trace is byte-identical to the fast core's.

## Hard, missing or unclear in the manual
- Section 8.4: "A number directly before a name multiplies: `2Q`". I first
  wrote `600 US` with a space, and that is a syntax error. Only the form with
  no space works. The manual is correct, but easy to misread.
- Section 5.1/9.5: the manual does not say how the bench models a pull-up on
  uio pins with drive off. The bench docstring does ("Pins 0-7 have
  pull-ups").
- Section 7.2 warns that `CH empty` cannot delimit messages. I decided to
  delimit on the host side by waiting (free reads) for IDLE, not by sending a
  length byte. A length byte would arguably be host-computed protocol work,
  and it would also cost a word.
- Unsure: TASK.md says nothing about the time from the last slot to the next
  reset. My net always completes the full 75 us slot before IDLE, and the
  next reset follows at least about 20 us later (host polling).
- Unsure: the judge's slave model. My net never reads the line, so the
  presence pulse cannot change its timing. The line is released from 0 to
  560 us after each reset, which covers the presence window (15-60 us +
  60-240 us).
