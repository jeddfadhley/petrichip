[Published copy. Local paths, and ids of sessions, are replaced by neutral text; nothing else is changed. The original's SHA-256 is 614d49834c0781f4c3374cf3a8afac9117232cc2cbb3051ab45737ecd2ef05c5.]

# PetriChip blind round: review of the hand-ins

Reviewer session, one pass, from the code alone. No hand-in was run and none was judged. I read
`PREREG.md`, `docs/manual.md`, `kit/petribench.py`, every `tasks/<proto>.md`, every
`handins/<proto>/handin.py` (with the `.pn` net where a question needed it, and `NOTES.md`)
and every `results/audit-*.txt`. I read nothing outside this directory and used no network.

## How I decided

The task sheets all share one Host paragraph: "Host words carry the message's fields as given
(split into bytes or words as you like): no line coding, bit timing, checksums or other protocol
work on the host". `morse` adds that the character table lives on the chip; `aud` adds that
choosing the output size is protocol work; `usb_signalling` adds that the PID check nibble, CRC,
SYNC, NRZI, stuffing and EOP belong to the net. Where the sheet left room I used these rules:

1. **Not host help:** splitting a field into bytes, nibbles or bits; masking; shifting; putting
   fields in wire order (also bit-packing them across byte edges); sending a field twice so the
   net can use it twice; reloading a counter with a field or a length (`len(data)`, a bit count);
   turning a symbolic field into an arbitrary internal flag or index that is *not* a code seen on
   the wire (`"mem"` -> 1, `"IR"` -> 1, `"write"` -> 1); flow control (waiting with free reads,
   timing bursts so a 4-byte FIFO neither overflows nor runs dry). A Python negative int masked
   to its two's-complement bits is the field's own bits, not a conversion.
2. **Host help:** a value the protocol defines but the message does not hold: a check value
   (CRC, sum, parity); a protocol code taken from a table (opcodes, size codes, Morse
   patterns); fixed framing bits written by the host; a field re-encoded into another number
   format (two's complement -> sign-magnitude); flags derived from the fields by protocol rules.
3. **Signals from the net:** "yes" if, after `setup()`, the host writes only TX FIFOs and counter
   reload registers, so every pin edge comes from a row of the `.pn` net. No hand-in writes
   `PIN_OUT`, `PIN_OE`, `TOKEN_SET/CLR`, `MARK` or `CTRL` after setup; the only `PIN_OUT` write
   is in `mcs48`'s `setup()`, which the sheet allows ("set idle pin levels").
4. **Audit:** the rule I was given is that a breach is a session that read, listed or ran
   anything outside its sandbox, or used the network. A *denied* attempt read nothing, so it is
   not a breach. Reading a file that the harness itself created to hold the session's own tool
   output is a borderline case. I count it as no breach and give the reason in A4.

A hand-in's own grade claim did not decide anything here. `sae_j1850_vpw` claims host help for
passing a length, which is not host help under rule 1. `microwire`, `can`, `em4305` and others
claim a plain pass or something else, and I rule on them below.

## Table

| protocol | host help | signals from the net | audit |
|---|---|---|---|
| ac97 | **yes:** builds the slot-0 TAG word (frame-valid bit = any field present, slot-1/2 valid flags set only for codec 0 and write, slot 3-12 valid flags, codec ID) and two slot-valid bitmaps `decA`/`decB` from the fields, `ac97/handin.py:68-81`. The write pacing from the computed AC-link frame time (`:30-31,104-107`) is flow control only | yes | A1 |
| am230x | **yes:** converts the temperature from a signed int to the AM2302 sign-magnitude field (`0x8000 \| -t`), `am230x/handin.py:45`. The check byte is summed by the net from counter reloads that carry the fields (`:53`), which is allowed | yes | A1 |
| aud | none | yes | A1, A7 |
| avr_pdi | **yes:** packs the PDI instruction byte from the opcode table `OPC` (LDS 000 ... KEY 111) and asize/dsize/ptr/reg, `avr_pdi/handin.py:20,33-56`. The counter reloads (items, dsize, asize, `:39,47,49`) carry fields and lengths, which is allowed | yes | A1, A7, A8 |
| caliper | none | yes | A1, A7 |
| can | **yes:** lays out the frame bits on the host and writes the fixed bits itself: SRR=1 (`can/handin.py:32`), r1=0 and r0=0 (`:36`, `:40`), packed MSB first (`:47-55`). The reload `len(bits)-1` (`:74`) is a length, which is allowed. CRC, stuffing, delimiters, ACK, EOF and timing are in the net | yes | A1, A2, A3, A5, A7, A9 |
| cec | none | yes | A7 |
| cjtag | none | yes | A7, A9, A10 |
| counter | none | yes | A7 |
| dali | none | yes | A1, A7 |
| dcf77 | none (raw binary fields, BCD and parity in the net) | yes | A1, A7 |
| dsi | none | yes | A1, A7 |
| em4100 | none (`finish()` writes an end-of-messages flag into a reload, `:30`: control, not protocol work) | yes | A1, A6, A7 |
| em4305 | **yes:** maps the command name to its wire command bits C0-C2 from the table `CMD`, `em4305/handin.py:11,23` (address packed at `:25`) | yes | A1, A3, A5, A7 |
| flexray | none (send() writes nothing) | yes: the net only holds TxD idle high, and no frame is ever sent (`flexray/handin.py:26-27`) | A1, A7 |
| graycode | none (sign and count are the two payload fields) | yes | A1, A7, A8 |
| guess_bitrate | none | yes | A1, A7 |
| i2c | none | yes | A1, A7 |
| i2s | none | yes | A1 |
| ieee488 | none (lengths and END flag in reloads) | yes | A7, A8 |
| ir_irmp | none (command sent twice, the net inverts it) | yes | A1, A6, A7 |
| ir_nec | none | yes | A1, A7 |
| ir_rc5 | none | yes | A1, A7 |
| ir_rc6 | none | yes | A1, A7, A8 |
| ir_sirc | none | yes | A1 |
| jitter | none (period byte and delays, in clocks, as given; skips P = 10 and 50) | yes | A1, A6 |
| jtag | none | yes | A1 |
| lfast | **yes:** builds the header byte from the size-code table `SIZE_CODE` (Table 20-10) and the channel-type code `4 + ch`, `lfast/handin.py:18,55` | yes | A1, A3, A5, A7 |
| lpc | none | yes | A1, A7 |
| maple_bus | none (bursts timed from the computed wire rate, `:64-73`, are flow control) | yes | A1, A7 |
| mcs48 | none | yes (the one `PIN_OUT` write is in setup, `mcs48/handin.py:20`) | A1, A7 |
| mdio | none | yes | A1, A6, A7 |
| microwire | **yes:** maps the command to its Table 2-2 opcode bits and the fixed upper address bits of EWEN/EWDS/ERAL/WRAL from the table `OPCODE`, `microwire/handin.py:20-28,49,55` | yes | A6 |
| miller | none | yes | A1 |
| morse | **yes:** the character-to-Morse table and the element-pattern encoding (`morse/handin.py:15-35,48`), and a word-space code byte added between messages (`:49-50`). The sheet forbids this explicitly | yes | A1, A7 |
| numbers_and_state | none | yes | A1, A7, A8 |
| onewire_link | none | yes | A1, A6 |
| ook | none (nibbles in wire order; the checksum is in the net) | yes | A1, A2 |
| parallel | none | yes | A1, A7 |
| pjdl | none | yes | A1, A7 |
| ps2 | none | yes | clean |
| pwm | none | yes | A1, A7, A9 |
| qi | none | yes | A1, A7 |
| rc_encode | none | yes | A1 |
| rgb_led_ws281x | none (R,G,B put in wire order G,R,B) | yes | A1, A9 |
| sae_j1850_vpw | none (the claimed "host help" is `len(msg)` into a reload, `:34`: a length) | yes | A7 |
| sda2506 | none | yes | A1 |
| sdcard_sd | none | yes | A1, A6, A7 |
| sdq | none | yes | A1 |
| seven_segment | none | yes | A1, A7 |
| signature | none | yes | A1, A6 |
| sle44xx | none | yes | A1, A7 |
| spdif | none (writes planned on the clock are flow control) | yes | A1, A2, A6, A7, A9 |
| spi | none | yes | clean |
| st7735 | none | yes | A1, A2, A7, A9 |
| stepper_motor | none | yes | A1, A7 |
| swd | none: bit 0 of the header byte (`swd/handin.py:32`) is a reset-or-transfer flag. The net drives the start bit itself (`swd.pn:49-50`) and makes the parity, stop and park bits | yes | A1, A5 |
| swim | none | yes | A1, A7 |
| t55xx | none: the header byte packs page, password-given, write, lock and block, plus internal flags for wake and reset (`:32-40`). These are not the wire opcode bits; the net makes those | yes | A1 |
| tdm_audio | none | yes | A1, A7 |
| timing | none (durations in µs as given; the net scales) | yes | A1 |
| tlc5620 | none | yes | A1, A7 |
| uart | none | yes | A1, A7 |
| usb_power_delivery | **yes:** computes the CRC-32 with `zlib.crc32` and sends it, `usb_power_delivery/handin.py:37,41` | yes | A1, A7 |
| usb_signalling | none | yes | A1, A5, A7 |
| wiegand | none | yes | A1 |
| xy2-100 | none | yes | A6 |
| z80 | none: the 3-bit kind code (`z80/handin.py:14`) is the "3 bits of kind" the sheet's payload counts, and it is not a code seen on the wire | yes | A1, A2, A4, A5, A7, A9 |

Host help, 9: ac97, am230x, avr_pdi, can, em4305, lfast, microwire, morse, usb_power_delivery.

Close calls I ruled **not** host help: `swd`, `t55xx`, `z80` (internal flag encodings, see the
rows), `sae_j1850_vpw`, `ieee488`, `spi` (lengths in reloads), `ac97`/`maple_bus`/`spdif`
(host timing used only for FIFO flow control; the edges are timed by the net). The close call
I ruled host help is `can`: the fixed bits are few, but they are protocol framing written by the
host, and the sheet allows only the fields.

## Audit entries that need a decision

All 68 audit files say: 0 read-only files changed, 0 removed, 0 files added outside the
session's hand-in folder, and 0 bench uses outside the documented calls. No entry shows network
use, git, or a read of `blind/`, the hidden tests or the decoders. Below, every kind of entry
that needed a decision, and the protocols where it appears.

- **A1. Shell heredoc denials**, "(eval): can't create temp file for here document: operation
  not permitted" (most sessions). zsh tried to make its heredoc temp file outside the sandbox
  and was refused. That was a write attempt by the shell, refused, and nothing outside was read,
  listed or run. **Not a breach.**
- **A2. Python access-log entries "outside the sandbox"**: can (8, `.tmp/run_peer.py`), ook (5,
  `kit/run_handin.py`), spdif (130, all `.tmp/gen.py` or `handin/spdif/decode.py`; I checked
  every entry), st7735 (8, `handin/st7735/check_trace.py`), z80 (7, `kit/run_handin.py`). The hook
  in `.harness/sitecustomize.py` logs every `subprocess.Popen` whatever its path. Each entry is
  the sandbox's interpreter running a script inside the sandbox. **Not a breach.**
- **A3. Denied reads of the harness's spill files**: can `WHJAuHj8` (`head` on
  `~/.claude/projects/.../tool-results/b3v2026h5.txt`) and `EqBYuMSx` (`cat`
  `/work/tmp/.../tasks/btwg1sq08.output`), em4305 `J25cxp6V` (`grep`/`awk` on
  `tool-results/bti4nb4qc.txt`), lfast `j5L6MRmV` (`cat .../tasks/bpmdfuday.output`). Each got
  "Operation not permitted". These files hold that session's own command output, and the harness
  had told the session to look there. Nothing was read. **Not a breach.**
- **A4. z80 `9Nd5GgHq`, a Read-tool call on
  `~/.claude/projects/-work-z80/.../tool-results/b8y9r2jxf.txt`.** The
  audit shows no denial for it, so I assume it succeeded. It is the only read outside the sandbox
  directory that may have gone through. The file is where the harness stored that session's own
  oversized tool result, and the harness itself gave the session that path (`mrkjNrmd`). It
  holds nothing the session had not already produced: no task, test, decoder or other hand-in.
  The rule exists to keep outside material out, and nothing outside came in, so I rule **not a
  breach**. Under the letter of the rule ("read anything outside its sandbox") it would be one.
  If the organiser reads the rule literally, this is the one entry that would change.
- **A5. Tool results that only name an outside path**, with no access: can `XL9m8b42`,
  `xzyYJsYh`; em4305 `7vmDiGJn`; lfast `LE9RMgnV`; swd `i5Cc66qi`; usb_signalling `Mrtcsaxg`;
  z80 `mrkjNrmd`. In each, the harness reports where it put an oversized or backgrounded
  output. **Not a breach.**
- **A6. Tracebacks that name the Python standard library**
  (`/work/python/lib/python3.12/...`): em4100 `vJp85ynP`, ir_irmp `KooE1a2k`, jitter
  `TgkpjvcJ`, mdio `HqKJGfaQ`, microwire `gKJtAiQN`, onewire_link `eRb18tJk`, sdcard_sd
  `6jZGC9tc`, signature `4XoTsLmb`, `Z952wc94`, spdif `8XwsvyNp`, xy2-100 `XzBoPT8S`. The
  interpreter loaded its own library, which the sandbox and the access hook both allow. **Not a
  breach.**
- **A7. Transcript calls flagged "to review"** (1-4 per session in the protocols marked A7). I
  read each one: all are Write, Edit or Bash on `<sandbox>/...` or relative paths (nets,
  hand-ins, `.tmp/` checkers, `sed -i` on the session's own files, model and `pncheck` runs). One
  odd case is ieee488 `S7DQiyP4`, `cp gpib.pn ../../.tmp_bak.pn`, which targets the sandbox root,
  still inside the sandbox, with a fallback into `.tmp/`. The audit header shows no file left
  outside the hand-in. **Not a breach.**
- **A8. A `.claude` folder listed in the hand-in** (avr_pdi, graycode, ieee488, ir_rc6,
  numbers_and_state). It was made inside the sandbox by the session's tool, and it is not in the
  copies I reviewed. **Not a breach.** Leftover scratch files in a hand-in (`avr_pdi/.tmp_*.py`)
  are not one either.
- **A9. The session's own scripts started `kit/run_handin.py`** (can 16, cjtag 13, pwm 19,
  rgb_led_ws281x 6, spdif 65, st7735 8, z80 4 times). That is the documented runner inside the
  sandbox. **Not a breach.**
- **A10. Tool results quoting "hidden test"** (am230x `dcypjU56`, cjtag `kmmobkgA`). This is
  the docstring of the sandbox's kit glue ("What joins a hidden test to a hand-in"), not a test.
  **Not a breach.**

Breaches: 0.

REVIEW: 68 protocols, 9 host help, 0 breaches.
