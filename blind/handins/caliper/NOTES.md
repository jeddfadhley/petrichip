# Caliper (24-bit Chinese scale) on PetriChip, feat-safe

## Grade claimed: pass

The host only splits the message into its fields, one byte each:
D0 <- counts & 0xFF, D1 <- counts >> 8, D2 <- negative (0/1), D3 <- inch (0/1).
That is 4 host words per message (limit 7), 0 in finish(). The host does no
bit placement: the net puts the bytes in the 24-bit word itself (bits 16-19
and 21-22 as zeros, sign at bit 20, unit at bit 23), and makes all CLK/DATA
timing and the 20 ms packet spacing.

## Net (caliper.pn)

- Places: 18 of 32 (IDLE A1-A4 L0 H0 L1 H1 L2 H2 L3 H3 L4 H4 L5 H5 GAP).
- Rows: 23 of 40; delayed rows: 18 of 24; immediate rows: 5.
- Counters: 4 (n = bit count for the two bytes, z = 4 zero bits, y = 2 zero
  bits, g = gap loop, reload 16).
- Channels: 4 (D0-D3, lsb, TX only; the input pin is unused).
- Pins: CLK = 8 (uo_out[0]), DATA = 9 (uo_out[1]), both start low (load writes
  PIN_OUT low; reset default is low too, so no start_high).

Timing at 50 MHz: CLK low 325 clocks (6.5 us), high 325 (6.5 us), period 650
(13 us, ~77 kHz). DATA changes on the same edge as the CLK falling edge (TASK
allows that), or 325 clocks before the first rise, so setup is 6.5 us. After
bit 23 CLK stays low; a counter loop (16 x 61,000 + 8,395 clocks plus the hops)
makes packet starts exactly 1,000,000 clocks (20.000 ms) apart when the host
is on time (it always is: it pushes the next message during the current
packet).

Start: the host writes D0, D1, D2, D3 in that order; the start row `load D3`
is enabled only when D3 has its byte, so all four bytes are there. The next
three rows load D0, D1, D2 one per clock. send() waits (free reads of Dk_CFG
TX-empty) until the previous message was taken before pushing, so the FIFOs
never overflow. finish() waits until the FIFOs are empty and IDLE is marked
again (last packet and its gap done).

## pncheck (check_text, feat-safe)

states 70, dead markings 0, pin waits 4. PASS on 1-safety, pin-driver
exclusion, counter-action exclusion, channel-action exclusion, deadlock
freedom, home-state reachability (home {IDLE}).

## How I checked the waveform

check_trace.py (in this folder) is a decoder written from TASK.md only: it
splits pulses into packets at 1 ms pauses, needs exactly 24 pulses per packet,
rebuilds the word LSB first from DATA at each rising edge, compares it with
counts | negative<<20 | inch<<23, and checks every period (10-16 us), high
(3-13 us), low (>= 3 us), DATA setup (>= 2 us before the rise), no DATA change
while CLK is high, CLK low at the start, and packet start spacing >= 18 ms.
Run on kit/run_handin.py traces with 12 messages (including 0/+/mm,
65535/-/inch, 12345/-/mm and random ones, two seeds): all OK, spacings
1,000,000 clocks, period 650, high 325, low 325, setup 325. Whole run
12,053,104 clocks (limit 30,000,000). The `--core plain` (model.py) trace is
byte-identical to the fast-core trace. Host rule: OK, 4 writes per send.

## Hard, missing or unclear in the manual; decisions

- Section 3.5: `load CH, PIN data CH` sends the old bit; I set the first DATA
  bit one hop after the loads, and do `shift` on the rising edge so the next
  bit is ready for the falling-edge `data` action (as in the 10.4 SPI net).
- Section 7.2: `CH empty` cannot tell a whole message from a partial one. I
  decided to use the write order (D3 last) as the "message complete" signal,
  which relies on the host writing the fields in order; send() does.
- Section 13: delays max 65,536 clocks, so the ~19.7 ms gap is a counter loop;
  the exact gap constant GE was tuned on the model (first try was 3 clocks
  short, 999,997).
- TASK: whether the host may pack sign/unit into one byte at bit positions 4/7
  is unclear ("no line coding"), so I sent each field as its own byte and let
  the net place the bits; it costs 4 words, within the 7 allowed.
- Unsure: TASK says DATA "may change on the same clock as the falling edge";
  I rely on that (both pins change on the same chip edge). The judge's tail
  and the RTL rerun were not available here; the RTL is said to match the
  model on every clock.
- Manual 9.5: Dk_CFG bit 8 "TX empty" is what the host polls; STATUS only has
  TX full.
