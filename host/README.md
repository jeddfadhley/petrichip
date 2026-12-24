# PetriChip host library

`petrichip.py` loads a net into the chip and moves bytes in and out. It is one file with no dependencies, for the microcontroller on a Tiny Tapeout board (MicroPython) or a PC.

**Status:** tested in simulation only, on the Python model and on the chip's Verilog. It also runs under real MicroPython on a PC, built from the same commit as Tiny Tapeout's board firmware v3.1.3: replaying SPI traffic recorded from the model, it sends the same bytes and gives the same results and errors. There the import needs a 44 KB heap and keeps 9 KB. Nothing has run on a microcontroller or a real chip, and `BoardSpi` has only met a fake `machine` module.

```python
from ttboard.demoboard import DemoBoard
from petrichip import Chip, BoardSpi

tt = DemoBoard.get()
tt.shuttle.tt_um_petrichip.enable()
tt.clock_project_PWM(50_000_000)
chip = Chip(BoardSpi())
chip.load(open("uart.bin", "rb").read())
chip.start()
chip.write(0, b"hello")      # out of uo_out[0], 115200 baud
print(chip.read(1, 5))       # in on ui_in[1]: wire the two together
```

Copy `petrichip.py` and `images/uart.bin` to the board first. `BoardSpi()` has the v3 demo board's pin numbers; pass your own for another board. No board? `python3 host/example_uart.py` runs the same thing on the model, and `host/example_four.py` runs UART, SPI and I2C together.

**Your own net.** On a PC, `python3 host/make_image.py my.pn my.bin`. It prints the channel, counter and place numbers to use.

| Call | What it does |
|---|---|
| `load(image)` | resets the chip, loads, checks. The net is left stopped. |
| `start(halt_on_fault=False)`, `stop()`, `running()`, `reset()` | `start` clears old faults and carries on where `stop` froze the net |
| `write(ch, data)`, `read(ch, n)` | wait for the 4-byte FIFOs, up to `timeout_ms`. `read(ch)` returns what is there. |
| `exchange(ch, data, ch2)` | for nets that return one byte per byte sent, such as SPI |
| `set_reload(counter, value)` | what a row's `reload` puts in the counter |
| `set_tokens(5, 7)`, `clear_tokens(5)`, `tokens()` | places, by number |
| `faults()`, `clear_faults()` | plain messages. An empty list is good. |

Every failure raises `PetriError` and says what to check. Bytes that had already arrived are in its `data`.

**Good to know**

- The chip cannot show its rows or reload values. `load` checks the rest, and that every row word was counted, but a wrong bit inside a row goes unseen.
- Some nets end a frame when their FIFO runs empty (SPI, I2C). Write up to 4 bytes before `start()` so they are sent as one frame.
- A FIFO holds 4 bytes. If the net receives faster than you read, `read` raises an error rather than skip bytes quietly.
- Do not `write` to a channel that a bridge fills. A byte can be lost and the chip does not report it.
- The default SPI clock is 250 kHz, so a load takes about 25 ms. The comment in `BoardSpi` says why, and how to go faster.

**Tests:** `PYTHONPATH=sw python3 -m pytest -q host/tests/test_petrichip.py`. `host/tests/mutants.py` breaks the library on purpose to prove the tests notice. `host/tests/rtl_host.py` runs it on the Verilog. `host/tests/record.py` and `replay.py` are the MicroPython check.
