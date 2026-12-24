# First drafts of the protocol nets (pre-netfmt, by an AI agent)

Superseded by nets/*.pn and nets/README.md (UART RX 5/8, I2C 13/16 with an ERR drain row, WS2812 constants renamed).

Written before `sw/petri/netfmt.md` existed; syntax follows SPEC.md section 3
(`SRC -> DST when GUARDS after D do ACTIONS`). Converted to `.pn` in `nets/`.

Timing rules used (SPEC 1.3): a row fires on its (DELAY+1)th consecutive
enabled clock; a place marked by a firing at t is visible at t+1; so a hop
into a row with DELAY D takes D+1 clocks. A self-loop with DELAY D repeats
every D+1 clocks. Pin changes appear the clock after firing.

## UART TX (B clocks per bit, LSB first)  3 places, 4 rows, 3 timed
    IDLE -> DATA                 do load D0, TX low, reload C0(=8)
    DATA -> DATA when C0 != 0 after B-1  do TX data, shift D0, dec C0
    DATA -> STOP when C0 == 0 after B-1  do TX high
    STOP -> IDLE after B-2       (B-2 so back-to-back frames are exactly 10B)

## UART RX  5 places (IDLE START BITS STOPW FRAME_ERR), 8 rows, 3 timed
Spec says 4/6: the stop check needs its own place (a timed row with a pin
guard would need the line high for the whole wait), and a non-halting error
needs two rows.
    IDLE  -> START when RX fall
    START -> BITS  when RX low after B/2-1   do reload C1
    START -> IDLE  when RX high              (glitch reject)
    BITS  -> BITS  when C1 != 0 after B-1    do shift D1, dec C1
    BITS  -> STOPW when C1 == 0 after B-1
    STOPW -> IDLE  when RX high              do push D1
    STOPW -> IDLE FRAME_ERR when RX low, no FRAME_ERR
    STOPW -> IDLE  when RX low, has FRAME_ERR

## SPI mode 0 controller (H clocks per half bit, MSB first)  5/7/3
    IDLE  -> SETUP                     do load D0, CS low, reload C0
    SETUP -> LO                        do MOSI data
    LO    -> HI after H-1              do SCK high, shift D0, dec C0
    HI    -> LO when C0 != 0 after H-1 do SCK low, MOSI data
    HI    -> DONE when C0 == 0 after H-1 do SCK low, push D0
    DONE  -> SETUP                     do load D0, reload C0
    DONE  -> IDLE when tx empty        do CS high
DATA reads the register before the row's own LOAD, so MOSI is set one hop
after the load (SETUP). Synchroniser: MISO sampled at the rise row firing,
which is H clocks after the fall, so H >= 4 for a peer that reacts at once.

## SPI device (mode 0)  4 places, 9 rows, 0 timed
    IDLE -> SETUP when CS low                do load D0, reload C0
    IDLE -> SETUP when CS low, tx empty      do reload C0   (echoes last byte)
    SETUP -> WR                              do MISO data
    WR -> WF when SCK rise                   do shift D0, dec C0
    WF -> WR when SCK fall, C0 != 0          do MISO data
    WF -> IDLE when SCK fall, C0 == 0        do push D0
    WR -> IDLE when CS high                  do MISO release
    WF -> IDLE when CS high                  do MISO release
    IDLE -> IDLE when CS rise                do MISO release

## I2C controller write (Q = quarter period)  13 places, 15 rows, 13 timed
    IDLE -> S1 when SCL high, SDA high, no ERR   do load D0, SDA low, reload C0
    S1 -> LO after 2Q-1                          do SCL low
    LO -> SET when C0 != 0 after Q-1             do SDA od_data
    SET -> RISE after Q-1                        do SCL release
    RISE -> LO when SCL high after 2Q-1          do SCL low, shift D0, dec C0
    LO -> ASET when C0 == 0 after Q-1            do SDA release
    ASET -> ARISE after Q-1                      do SCL release
    ARISE -> ACKED when SCL high, SDA low after 2Q-1   do SCL low
    ARISE -> NSTOP ERR when SCL high, SDA high after 2Q-1 do SCL low
    ACKED -> LO                                  do load D0, reload C0
    ACKED -> P1 when tx empty after Q-1          do SDA low
    NSTOP -> P1 after Q-1                        do SDA low
    P1 -> P2 after Q-1                           do SCL release
    P2 -> P3 when SCL high after 2Q-1            do SDA release
    P3 -> IDLE after 2Q-1
Host puts the address byte (addr<<1|0) first in the FIFO.

## WS2812 (50 MHz: T0H 20, T0L 43, T1H 40, T1L 23 clocks)  7/10/5
    IDLE -> NEXT                       do load D0, reload C0
    NEXT -> H0 when C0 != 0, bit == 0  do DOUT high, shift D0, dec C0
    NEXT -> H1 when C0 != 0, bit == 1  do DOUT high, shift D0, dec C0
    H0 -> L0 after T0H-1               do DOUT low
    H1 -> L1 after T1H-1               do DOUT low
    L0 -> NEXT after T0L-2
    L1 -> NEXT after T1L-2
    NEXT -> NEXT when C0 == 0          do load D0, reload C0  (+1 clock/byte)
    NEXT -> RST when C0 == 0, tx empty
    RST -> IDLE after 14000-1          (280 us)

## 1-Wire reset/presence (single shot; REQ initially marked)
    REQ  -> RLO                 do DQ low
    RLO  -> WAIT after 24000-1  do DQ release   (480 us)
    WAIT -> SAMP after 3500-1   (70 us)
    SAMP -> REC PRESENT when DQ low
    SAMP -> REC ABSENT  when DQ high
    REC  -> DONE after 20500-1  (410 us)

## Two senders, one wire  7/8/6
UART TX A (D0,C0) and B (D1,C1) on one pin; start rows also consume
BUS_FREE, STOP -> IDLE returns it. Lower row (A) wins ties: B can starve if
A's FIFO never empties (no fairness; noted). mutex {A.DATA A.STOP} {B.DATA B.STOP}.

## Four at once
UART TX (D0 C0) + UART RX (D1 C1) + SPI ctrl (D2 C2) + I2C ctrl (D3 C3);
needs 4 channels and 4 counters. 3+5+5+13 = 26 places, 4+8+7+15 = 34 rows,
3+3+3+13 = 22 timed.
