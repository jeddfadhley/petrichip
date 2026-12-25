# PetriChip showcase demos

Nets that show what a Petri-net protocol chip is good at: handshakes with
many parties, exclusion and fairness, watching a bus, backpressure, several
chips cooperating, and safety you can check. Format: `sw/petri/netfmt.md`.
Tests: `sw/tests/test_demos_*.py` (each net on the cycle-exact model against
reference peers written in the test, random data, exact clock checks, plus
pncheck). Run with `cd sw && python3 -m pytest tests/test_demos_*.py`.

Two kinds of net appear:

* **chip nets** run on the chip and talk to the world through pins;
* **system nets** (`*_bus.pn`, `*_system.pn`) are for the checker only: the
  chip and its partners in one net, each wire replaced by places, so
  pncheck can prove a property that spans several devices. A test checks
  that the chip net's pin guards match the system net's joins.

pncheck searches every state of its abstraction, for any pin inputs, timing and
priority (SPEC section 3). A safety property is 1-safety, PINCLASH or mutex.
Deadlock and home-state are about the abstraction only.

## Sizes

Every net in this table but `uart_spi_bridge4.pn` (44 places) fits the finished chip (`feat-safe`: 32 places, 40 rows, 24 timed,
8 counters, 4 channels).

Counted by the assembler. Preset = smallest preset in `sw/petri/config.py`
the net fits (4x2 = 16/16/16/2/1, SPEC = 32/48/32/4/2, BIG = 64/64/48/8/4).

| Net | Places | Rows | Timed | Counters | Channels | Preset |
|---|---|---|---|---|---|---|
| `gpib_talker.pn` | 11 | 11 | 2 | 0 | 1 | 4x2 |
| `gpib_bus.pn` (system) | 16 | 16 | 0 | 0 | 0 | 4x2 |
| `i2c_referee.pn` | 21 | 38 | 1 | 1 | 0 | SPEC |
| `i2c_referee_36.pn` | 19 | 36 | 1 | 1 | 0 | SPEC |
| `uart_spi_bridge2.pn` (2 slots) | 22 | 28 | 14 | 2 | 2 | SPEC |
| `uart_spi_bridge4.pn` (4 slots) | 44 | 56 | 28 | 2 | 4 | BIG |
| `token_ring.pn` (per chip) | 6 | 8 | 5 | 1 | 1 | 4x2 |
| `token_ring_system.pn` (system) | 15 | 15 | 0 | 0 | 0 | 4x2 |
| `fair_senders.pn` | 9 | 10 | 6 | 2 | 2 | SPEC |
| `i2c_ctrl_rw.pn` | 28 | 36 | 22 | 1 | 2 | SPEC |
| `railway.pn` | 18 | 14 | 2 | 0 | 0 | SPEC |
| `drums.pn` | 13 | 14 | 9 | 3 | 0 | SPEC |

## Pins and the host

Engine inputs 12, 13 and 14 are the pads of the host SPI (CS_N, SCK, MOSI), so
a net that reads them sees host traffic. The GPIB, I2C referee and railway nets
read only free inputs: 0-7, 8-11 and 15. Outputs 8-14 have their own pads.
`token_ring.pn` (TIN) and both `uart_spi_bridge` nets (URX) read pin 12. On the
chip they work only while the host leaves SPI alone. The token ring needs more:
pin 12 is the host's chip select, and an ordinary SPI frame ends with it high,
which a waiting chip takes for a token. So the ring needs a switch on that pad,
and the host library alone cannot start it ([ALL-NETS.md](../../notes/ALL-NETS.md)).

## Through the chip's pins

`test/test_nets.py` loads eight nets over SPI and runs each for 40,000 clocks
on the chip's Verilog: `four`, `spi_ctrl`, `spi_dev`, `i2c_ctrl`, `ws2812`,
`gpib_talker`, `i2c_referee` and `railway`. Simple partners react to the pins.
It records every output pin on every clock.

    cd test && mkdir -p sim_build
    make COCOTB_TEST_MODULES=test_nets TRACE_OUT=$PWD/sim_build/nets

`test/nets_gl.py` runs the same nets on a layout's gates and compares the two
records. It needs the PDK and that layout's netlist. The comparison shows that
two builds agree. `sw/tests` checks that the protocols are right.

## 1. GPIB (IEEE-488) three-wire handshake

`gpib_talker.pn`: one talker; DIO1-8 open drain on pins 0-7, DAV on 8,
NRFD in 9, NDAC in 10. Per byte: unroll the 8 bits onto DIO (8 immediate
rows, one shift each), then **one** row asserts DAV, guarded `NRFD high,
NDAC low after S-1` (S-clock settle time, and no DAV when no listener is
present). DAV is released when NDAC has been high for S clocks, so a shorter spike
on NDAC does no harm. S = 100 is 2 us at 50 MHz, the settling time (T1) that
IEEE 488.1 asks for with open-drain drivers.

The net puts each byte's bits on the wires as they are. GPIB data lines are
active low, so the host must invert every byte before it writes it.

Test: three reference listeners (fast 0-2, medium 3-25, slow 40-160
clocks per step, random per byte), NRFD/NDAC wired-OR. 40 random bytes, 4
runs, S = 4, 8, 20, 100: every listener receives every byte in order; at each
DAV fall the NRFD input was high and NDAC low for exactly the S clocks the
guard saw, and stays high through the fall; DIO settled >= S clocks before
DAV and stable while DAV is low; DAV rises only after all three accepted.
With no listener, or all stuck not-ready, DAV never moves.

The first gate-level run (`gates/logs/nets.log`) and the first outside decoder run used
earlier versions of the talker: S = 8 and S = 100, both without the NDAC wait. Both runs
were repeated with this version (`notes/GATES.md`, `notes/OUTSIDE-DECODERS.md`).

**What is proved.** `gpib_bus.pn` models the talker and the three
listeners with the wired-OR lines as joins (NRFD high = all three in RDY,
NDAC high = all three in ACC). pncheck, 56 states, complete:
`mutex {T.ASSERTING} {any listener in BUSY/ACC/WAIT}` PASS, i.e. **at the
step where the talker asserts DAV, no listener holds NRFD**; and
`mutex {T.REL} {any listener in RDY/BUSY}` PASS: **the talker releases DAV
only when every listener has accepted the byte**. Also 1-safe, deadlock
free, home state. A test drops listener 3 from the join and the first
mutex FAILS. On the chip net (pins free) pncheck proves 1-safety, no
PINCLASH, deadlock freedom and home state (11 states); a structural test
checks that the only DAV-low row is guarded exactly by NRFD high and NDAC
low. The pin-level statement holds up to the 2-flop synchroniser: the
guard sees NRFD as it was 2 clocks earlier, which is safe because a
listener only asserts NRFD in answer to DAV.

## 2. I2C protocol referee

`i2c_referee.pn`: SCL (in 8) and SDA (in 9) are inputs only; ALARM is
pin 8. The net tracks START, address byte with its R/W bit, ACK, data bytes,
repeated START and STOP, and flags four fault types. Each drops a token on
the sticky `ERR` place and raises ALARM (the host clears `ERR`, ALARM
drops two clocks later):

| Fault | Rule | Detected by |
|---|---|---|
| start_mid | SDA falls while SCL high inside a byte (bits 2-8, ACK) | `H/AKH -> HUNT E1 when SDA fall` |
| sda_change | SDA rises while SCL high inside a byte | `H/AKH -> HUNT E1 when SDA rise` |
| nack | NACK on the address byte or a write byte (read NACK is legal) | `AKL -> HUNT E1` |
| timeout | SCL low longer than TO clocks, any state | watchdog `WD -> WDF E2 after TO-1` |

The watchdog is a separate two-place net running beside the byte tracker:
concurrency for free. At a byte boundary, SCL high with an SDA edge is a
legal repeated START or STOP. After a byte fault the referee waits for the
next STOP.

Limits: there is no 50 ns spike filter, which Fast-mode asks for, so one 20 ns
spike can give a wrong verdict. TO is a choice, because the I2C specification sets
no limit on SCL low. With TO = 1000 (20 us) a bus below 25 kHz always alarms.

Test: random legal bus (1-2 segments joined by repeated START, reads and
writes, 1-4 data bytes, random quarter period 3-12 clocks) with every
second transaction carrying one injected fault, cycling the four types,
at a random byte and bit. 3 seeds x 48 transactions (8 more seeds run by
hand): **detection 18/18 per fault type, each by its own row, exactly once;
0 false alarms in 72 legal transactions**; legal SCL low of TO-10 clocks is
quiet. A START mid-byte is not injected on the ACK bit: SDA must first be
high, which is a NACK, and the referee reports that first.

**What is proved** (pncheck, 1305 states, complete): 1-safe, no PINCLASH,
deadlock free; `mutex {IDLE} {byte kinds}` (the bus is never idle with a
transaction token left over), `mutex {ADDRB} {RDA} {WRA} {RD} {WR}` (at
most one byte kind), and `mutex {ERR} {ALQ}`: **whenever ERR is set the
alarm is raised**. All for any SCL/SDA input sequence. Home state FAILs by
design: `ERR` waits for the host.

**A smaller version.** `i2c_referee_36.pn` is the same referee in 36 rows. The
kind of byte is held in three places instead of five. With `uart_tx.pn` it uses
40 of the shipped chip's 40 rows, so the chip can referee a bus and send UART
bytes at once. The tests above pass on it, and on random buses its ALARM, ERR,
IDLE and HUNT equal those of the 38-row net on every clock. That is tested, not
proved. The tests are in `sw/tests/test_demos_i2c_referee_36.py`, on the Python
model. It was also run on the RTL, where all 36 rows fired, with a test bench that
is not in this repository. pncheck: 1280 states alone, 14,080 with the UART
sender, the same verdicts. Recorded results elsewhere in this repository use the
38-row net, except job 5 in `notes/HEAD-TO-HEAD.md`.

## 3. UART -> SPI bridge with backpressure

`uart_spi_bridge2.pn` (SPEC) and `uart_spi_bridge4.pn` (BIG), generated by
`make_bridge.py` (a test checks the files match). URX in 12; SPI out SCK
10, MOSI 11, CS_N 8 (mode 0, LSB first, one byte per CS_N frame); CTS_N 9
(low = clear to send).

These nets do not use the chip's channel bridge (SPEC 1.5), which came later
and which `nets/bridge_uart_spi.pn` shows. Their buffer is the channels' shift
registers: a ring of K one-byte slots. The UART receiver
shifts a byte straight into slot k; the SPI sender shifts it out of the
same register. Each slot holds one token, `FREE_k` or `FULL_k`; the
receiver's and the sender's position tokens walk the ring in the same
order, which is what makes it a FIFO. CTS_N goes high when the slot the
receiver will fill next is not free. No headroom slot is needed: only the
receiver takes a free slot, so "free when CTS was seen low" stays true
until the start bit arrives. Throughput = the slower side.

Test: a reference UART sender that starts a frame only after seeing CTS_N
low (random gaps), and a reference SPI device that checks every CS_N frame
is exactly 8 bits. 60 bytes per run. SPI slower (H = 24 vs B = 16): CTS_N
throttles, the sender is blocked, and CS_N frames run back to back at
exactly 17H + 1 clocks. SPI faster: never throttled. 3 random-rate seeds
(B 12-40, H 4-30, gaps up to 400 clocks). **Every run: the SPI device
receives exactly the bytes sent, in order**, for K = 2 and 4 (14 runs).

**What is proved** (pncheck complete, 566 states K = 2, 3004 states
K = 4): 1-safe, no PINCLASH, deadlock free, home state; per slot k,
`mutex {receiving k} {sending k}` (**a shift register is never written and
read at once**), `mutex {receiving k} {FULL_k}` (**a byte is never
overwritten before it is sent**) and `mutex {sending k} {FREE_k}` (**never
sent twice or from an empty slot**). Order follows from the ring structure.

## 4. Token ring of three chips

`token_ring.pn`, the same net on every chip: BUS (pin 0) is one shared
open-drain UART line; TOUT (8) of each chip is wired to TIN (12) of the
next. The chip holding the token sends at most one byte from its FIFO,
then passes the token with a W-clock pulse; the receiver needs TIN low
(re-arm) then high for W/2 clocks (glitch filter). The host gives exactly
one chip the token by writing MARK before RUN.

Test: three (and five) `Model` instances stepped in lockstep, cross-wired
in a ring, the bus a wired-AND; each chip's host pushes random bytes at
its own random rate for 60,000 clocks. Checked every clock: **at most one
chip talking (TX/STOP), at most one holding the token, at most one driving
the bus**. Every frame decodes; attributing frames to the talker, each chip's
bytes arrive complete and in order (4 runs, 3 or 5 chips). With empty FIFOs
the token circulates A, B, C, A... with an exact hop of W/2 + 3 clocks.

**What is proved.** `token_ring_system.pn` is the three chips as one net,
each token pulse in flight a place W_XY. pncheck (12 states, complete):
`mutex {A.TALK} {B.TALK} {C.TALK}` PASS (**only one chip ever talks**) and
the six-group mutex over {chip holds} and {pulse in flight} PASS (**the
token is never duplicated**); deadlock free, home state. Starting it with
two tokens makes the talk mutex FAIL (a test). The chip net alone: 1-safe,
no PINCLASH, deadlock free, home state (14 states). The system net
abstracts each pulse to one place; the pulse protocol itself (re-arm,
filter, W vs W/2) is what the three-model test checks. The models' hosts do not
use the SPI pads; the limit at the top of this page applies on the chip.

## 5. Fair two-sender arbitration

`fair_senders.pn` fixes the starvation in `nets/two_senders.pn` (which is
left as it was) with one alternation token, `TURN_A` / `TURN_B`, and the
chip's own conflict rule (lower row wins) as the tie-break. Four start rows
pinned to slots 32-35: A on its turn (turn passes to B), B on its turn,
A out of turn, B out of turn. An out-of-turn row is only reached when the
in-turn row is not ready, i.e. that sender's FIFO is empty, so the wire is
never held for a sender with nothing to say. One place and two rows more
than the unfair net.

Test: both FIFOs full: frames alternate A B A B ... (40 frames) and stay
back to back at exactly 10B, where the original sends all of A's bytes
first. Greedy A and trickling B (4 seeds, 50 frames): both byte streams
arrive in order, and **a byte at the head of B's FIFO starts within 2
frame times (worst seen 319 clocks, bound 320)**. Same traffic on the
original net: B waits 3964 clocks (about 25 frames).

**What is proved** (pncheck, 22 states, complete): 1-safe, no PINCLASH,
deadlock free, home state, `mutex {A.DATA A.STOP} {B.DATA B.STOP}`
(frames never overlap) and `mutex {TURN_A} {TURN_B}`. Fairness itself
depends on priority and FIFO state, which pncheck abstracts away, so it is
shown by the tests, not proved.

## 6. I2C controller with reads and repeated START

`i2c_ctrl_rw.pn` extends `nets/i2c_ctrl.pn` (left unchanged; its write
engine, ACK check, NACK handling and clock stretching are reused as they
are). New: a **command channel** C (channel 1). Each command byte is
decoded by testing and shifting C's end bit, a small instruction decoder
built from places: `S` (START, or repeated START when the bus is ours),
`P` (STOP), `W` (write the next D0 byte; addresses are W too), `RA` / `RN`
(read a byte into D0's RX FIFO, ACK / NACK it). Between commands the
controller holds SCL low. A register read is `C: S W W S W RA RN P`,
`D0: addr|0, reg, addr|1`. Adds 15 places, 20 rows over the original.

Test: reference register-file target (256 registers, auto-increment
pointer, repeated START, ACKs only its own address, holds SCL low up to
4Q after any fall with p = 0.5). 5 runs (Q = 4, 5, 6, 8, 13; one without
stretching), 8 random transactions each from {write, register read with
repeated START, plain read, wrong address}: **every read returns the
reference register values, the target's register file equals the
reference after the run**, wrong addresses end in STOP + ERR with both
FIFOs drained, START/STOP counts match, SDA moves with SCL high only at
START, repeated START and STOP, and every other SCL high is exactly
2Q + 2 clocks.

**What is proved** (pncheck, 83 states, complete): 1-safe, no PINCLASH,
deadlock free, and `mutex {ERR} {every bus-driving place except the STOP
sequence}`: **after a NACK the controller only completes the STOP, and
touches the bus again only after the host clears ERR**. Home state FAILs by
design (ERR waits for the host), as for the original.

## 7. Railway interlock

```
   X ===\
         >==== M        2 trains, 3 sections, 1 set of points
   Y ===/               start: trains in X and Y
```

`railway.pn`: inputs track circuits OCC_M/X/Y (8-10), points detection
PD (11), driver buttons REQ_XM/YM/MX (uio 0-2) and REQ_MY (15); outputs points motor PNT
(8, low = normal = M-X) and four signals SIG_XM/YM/MX/MY (9-12, high =
proceed). Each section has a FREE token: a route takes its destination's
token when it is set, and gives back its origin's when the train has left
the origin. Facing routes (M into X or Y) also take the points lock,
drive the points, and clear the signal only after PD has shown the right
position for D clocks. A signal returns to danger when the train enters.
Four routes, 14 rows, no counters: the whole interlocking fits on one
page and in one picture (`railway.dot`, from `asm.assemble_full().dot()`;
a test keeps it current).

Test: two simulated trains that move only on a proceed signal (random
reaction, entry and clearing times), a points motor with 20-80 clock
travel, and drivers pressing all four buttons at random, including
impossible and overlapping requests. 5 seeds x 60,000 clocks (351-379
completed moves each, every route used), plus all four buttons held at
once. Checked every clock: **never two trains in one section, at most one
signal at proceed, a proceed signal leads into an empty section, a facing
signal shows proceed only with the points commanded and detected the right
way, and the points are never commanded to move while a facing move is
cleared or in progress**.

**What is proved** (pncheck, 13 states, complete), for every possible
sequence of track-circuit, detection and button inputs:
`mutex {XM.CLR XM.OCC} {YM.CLR YM.OCC}`: **never two trains cleared into
one section** (M is the only section two routes lead into);
`mutex {XM.CLR} {YM.CLR} {MX.CLR} {MY.CLR}`: at most one signal off;
`mutex {MX.*} {MY.*}`: the points are never claimed by both facing routes;
and `mutex {FREE_d} {routes into d}` for each section: a route is set only
while it holds its destination's token. Also 1-safe, no PINCLASH, deadlock
free, home state. With route Y->M's reservation removed, pncheck FAILs the
first mutex and prints the firing sequence that clears two trains into M
(a test). What the proof assumes: the initial marking matches the real
trains (X and Y occupied), and track circuits and detection are honest.

## 8. Polyrhythm drum machine

`drums.pn`: three loops play 3, 4 and 5 evenly spaced beats per bar on
pins 8, 9 and 10 (W-clock pulses). The `BAR` token forks to all three at
the downbeat; each loop counts its beats on its own counter; the join
(all three `DONE`) makes the next `BAR`. Fork and join are the whole
synchronisation: no loop can run ahead. The last gap of each loop is 3
clocks shorter to pay for the join/fork hops, so bars are exactly L
clocks. 13 places, 14 rows, 3 counters.

Delays are 16-bit, so at 50 MHz one gap is at most 65,536 clocks (1.3 ms); the
intended use is a slow chip clock (the Tiny Tapeout board sets it): at
24 kHz, L = 48000 is a 2-second bar (120 BPM, 4/4) and one clock is one
audio sample. `drum_wav.py [out.wav] [--bars N]` runs the net on the model
at that rate and gives each pin's rising edges a voice (kick, snare, hat);
4 bars render in about 2 s. The WAV is not committed.

Test: L = 600, 1200, 2220 with W = 10, 7, 30, five bars: every beat lands
exactly on the L/k grid, every pulse is exactly W clocks, all three pins
rise together on every downbeat, exactly L apart. Disturbance: the host
removes loop C's token mid-bar and puts it back late as DONE; A and B wait
at the join and the next bar is in step again. WAV: 2 bars give 6/8/10
hits.

**What is proved** (pncheck, 961 states with the counters tracked,
complete): 1-safe, no PINCLASH, no counter clash, deadlock free, home
state `{BAR}` reachable from every state, and `mutex {BAR} {every playing
place}`: **a new bar never starts while any loop is still playing**.
