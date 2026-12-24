<!---
This file is used to generate your project datasheet.
-->

## How it works

PetriChip runs pin protocols as timed Petri nets. A net has places, which hold one token or none, and rows, which move tokens between places. You load the net over SPI, so the protocol can change after the chip is made.

A row fires when all its input places hold tokens and its conditions are true. A condition can be a pin level or edge, a counter compared with zero, a data bit, another place, or a wait of up to 65,536 clocks. A firing row can change two pins, change one counter and act once on a data channel (load a byte, shift a bit or store a byte).

The chip checks every row on every clock. It has no program counter, and separate nets run side by side. When two ready rows want the same token, the lower-numbered row takes it.

| Part | Count |
|---|---|
| Places | 32 |
| Rows | 40, of which 24 can wait |
| Counters | 8, each 8 bits |
| Data channels | 4, each an 8-bit shift register with a 4-byte send FIFO and a 4-byte receive FIFO |
| Protocol pins | 16 |

Protocol pins map to the Tiny Tapeout pins like this:

| Protocol pin | Output | Input |
|---|---|---|
| 0 to 7 | `uio[0]` to `uio[7]`, driven only when the net enables them | the same pins |
| 8 to 14 | `uo[0]` to `uo[6]`, always driven | `ui[0]` to `ui[6]` |
| 15 | none | `ui[7]` |

The 16 pin numbers reach 23 pads, because pins 8 to 14 each have an output pad and an input pad.

`ui[4]`, `ui[5]` and `ui[6]` also carry the host SPI. A net that reads protocol pins 12 to 14 sees the host's traffic.

`sw/petri/asm.py` turns a `.pn` text file into register writes. `sw/petri/pncheck.py` searches the states a net can reach before you load it. It reports a place that could get two tokens and rows that could act on one pin, counter or channel together. It does not check timing.

`sw/petri/netfmt.md` describes the text format, and `nets/` has examples for UART, SPI, I2C, WS2812, 1-Wire reset, GPIB and Modbus.

The design is written in Hardcaml. It has been tested in simulation, with formal proofs of parts of it and gate-level tests of the finished layout. With nominal wiring, the layout meets 50 MHz at the slow corner (1.08 V, 125 °C) with 0.194 ns to spare. With our own maximum-wire models, built from PDK data, it misses 50 MHz there by 0.049 ns and passes at 20.05 ns. If the wire resistance is also taken at 125 °C, it misses by 0.122 ns and passes at 20.13 ns ([notes/WIRE-CORNERS.md](https://github.com/jeddfadhley/petrichip/blob/main/notes/WIRE-CORNERS.md)). No chip has been made.

## How to test

You need a computer with Python 3 and a Raspberry Pi Pico or similar board running MicroPython. The Tiny Tapeout demo board's microcontroller can do the Pico's job. The test loads a UART transmitter, sends two bytes and reads them back from `uo[0]`. It runs at 1,000 baud so the Pico can sample the line without a UART or a scope.

1. In a copy of this repository, turn the net into register writes:

```sh
python3 -c 'import sys, json; sys.path.insert(0, "sw"); from petri import asm; t = open("nets/uart_tx.pn").read().replace("B = 434", "B = 50000"); print(json.dumps(asm.image_writes(asm.assemble(t))))' > net.json
```

2. Copy `net.json` to the Pico.
3. On the demo board, select this project. On your own wiring, connect the eight signals below at 3.3 V, plus ground, and change the GPIO numbers. The numbers shown are those of the demo board v3 in the Tiny Tapeout SDK.
4. Run this on the Pico:

```python
import json, time
from machine import Pin, PWM, SoftSPI, freq

CS, SCK, MOSI = 21, 22, 23              # ui[4], ui[5], ui[6]
MISO, UTX = 40, 33                      # uo[7], uo[0]
START, RST, CLK = 24, 14, 16            # ui[7], rst_n, clk

freq(100_000_000)
cs = Pin(CS, Pin.OUT, value=1)
start = Pin(START, Pin.OUT, value=1)    # uo[0] to uo[6] start high
rst = Pin(RST, Pin.OUT, value=0)
utx = Pin(UTX, Pin.IN)
clk = PWM(Pin(CLK), freq=50_000_000, duty_u16=32768)
sck, miso = Pin(SCK), Pin(MISO)
spi = SoftSPI(baudrate=1_000_000, polarity=0, phase=0,
              sck=sck, mosi=Pin(MOSI), miso=miso)
time.sleep_ms(1)
rst.value(1)
time.sleep_ms(1)

def write(addr, words):
    data = b"".join(w.to_bytes(2, "big") for w in words)
    cs.value(0)
    spi.write(bytes([addr]) + data)
    cs.value(1)

def read(addr):
    cs.value(0)
    spi.write(bytes([0x80 | addr]))
    r = 0
    for i in range(16):
        r = r << 1 | miso.value()       # read MISO before SCK rises
        sck.value(1)
        sck.value(0)
    cs.value(1)
    return r

print(hex(read(0x7F)))                  # the chip's ID: 0x5043
for addr, words in json.load(open("net.json")):
    write(addr, words)
write(0x01, [1])                        # CTRL: run
for byte in b"Hi":
    write(0x15, [byte])                 # D0_FIFO: send one byte
    while utx.value():                  # wait for the start bit
        pass
    time.sleep_us(1500)                 # middle of data bit 0
    got = 0
    for i in range(8):
        got |= utx.value() << i
        time.sleep_us(1000)
    print(chr(got), "stop bit", utx.value())
```

It should print `0x5043`, `H stop bit 1` and `i stop bit 1`. If the ID is wrong, check the clock, the reset and the four SPI wires first.

The host SPI is mode 0, most significant bit first. Read `MISO` before `SCK` rises or right on the edge. The last bit of each word lasts only 3 to 4 chip clocks (60 to 80 ns) after it. A transfer is one command byte (bit 7 set for a read, then a 7-bit address) followed by 16-bit words. In simulation `SCK` runs at up to 1/8 of the chip clock: 6.25 MHz at 50 MHz. Keep `ui[7]` steady from the start of reset until 5 clocks after it ends. High makes `uo[0]` to `uo[6]` start high, and low makes them start low.

This script has only been run in simulation, where stand-ins for the MicroPython pin, SPI and time calls drove the chip's Verilog. It has not been run on a Pico.

## External hardware

The test above needs no extra parts. I2C, 1-Wire and other open-drain buses need pull-up resistors on their `uio` pins.
