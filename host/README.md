# PetriChip host library

`petrichip.py` loads a net into the chip and moves bytes in and out. It is one file with no dependencies, for the microcontroller on a Tiny Tapeout board (MicroPython) or a PC.

**Status:** tested in simulation only, on the Python model and on the chip's Verilog. It also runs under real MicroPython on a PC, built from the same commit as Tiny Tapeout's board firmware v3.1.3: replaying SPI traffic recorded from the model, it sends the same bytes and gives the same results and errors. There the import needed a 44 KB heap and kept 9 KB. That was before checked images and the self-test were added, which have run under CPython only. Nothing has run on a microcontroller or a real chip, and `BoardSpi` has only met a fake `machine` module.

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

**Your own net.** On a PC, `python3 host/make_image.py my.pn my.img`. It checks the net, writes an image that `load` accepts, and prints the channel, counter and place numbers to use. See [Checked images](#checked-images-and-the-load-self-test).

| Call | What it does |
|---|---|
| `load(image, reset=True, test=None, unchecked=None)` | resets the chip, loads, checks. If your transport cannot reset, reset the chip yourself and pass `reset=False`; old counter values, waits and FIFO bytes then stay. The net is left stopped. Returns a text that says what is known about the net. |
| `start(halt_on_fault=False)`, `stop()`, `running()`, `reset()` | `start` clears old faults and carries on where `stop` froze the net |
| `write(ch, data)`, `read(ch, n)` | wait for the 4-byte FIFOs, up to `timeout_ms`. `read(ch)` returns what is there. |
| `exchange(ch, data, ch2)` | for nets that return one byte per byte sent, such as SPI |
| `set_reload(counter, value)` | what a row's `reload` puts in the counter |
| `set_tokens(5, 7)`, `clear_tokens(5)`, `tokens()` | places, by number |
| `faults()`, `clear_faults()` | plain messages. An empty list is good. |

Every failure raises `PetriError` and says what to check. Bytes that had already arrived are in its `data`.

**Good to know**

- The chip cannot show its rows or reload values. `load` checks the rest, and that every row word was counted, but a wrong bit inside a row goes unseen. `load(image, test="quiet")` looks for one.
- Some nets end a frame when their FIFO runs empty (SPI, I2C). Write up to 4 bytes before `start()` so they are sent as one frame.
- A FIFO holds 4 bytes. If the net receives faster than you read, `read` raises an error rather than skip bytes quietly.
- Do not `write` to a channel that a bridge fills. A byte can be lost and the chip does not report it.
- The default SPI clock is 250 kHz, so a load takes about 26 ms. The comment in `BoardSpi` says why, and how to go faster.
- At 250 kHz a steady UART stream works only up to about 53,000 baud, and 115,200 baud, 100 kHz I2C and WS2812 LEDs all fail. Shorter messages with pauses fit in the 4-byte queues. At 6.25 MHz all of them work in simulation. `notes/THROUGHPUT.md` has the table.

## Checked images and the load self-test

`python3 host/make_image.py my.pn my.img` assembles the net, runs `pncheck` and then the second checker, `checker2/pn2`, if it is built. The image holds the net, the result, the SHA-256 of the net's text, a version of the tools and a self-test. If the second checker was not used, the image says so.

- Unless every line is a PASS, **nothing is written**.
- **A net that stops on purpose** needs its stop named: `--allow-stop uart_rx.FRAME_ERR`. That accepts one thing: the net cannot get back to its start, or nothing can fire, until the host clears that place. `pncheck` runs again with the host clearing it, and every line must then hold, so another dead end is still refused. A pin clash, a lost token, a counter or channel clash, a broken `mutex` line, an unfinished search and a refused net can never be named. `load` accepts the image and its text says what the host has to clear.
- `stops.json` lists the names the library nets need. A test compares it with what `pncheck` reports.
- `--force` writes the image whatever is wrong, marked UNCHECKED. `load` refuses it unless you name the net: `load(image, unchecked="my.pn")`.
- `load` refuses a damaged image. Its text says how many positions were searched and that no checker looked at timing.
- Plain images (`--raw`, or a list of words) load as before. The text says that nothing is known about them.
- **The hash is not a signature.** It finds damage. Someone who wants to fake a PASS can.

**The self-test.** Rows cannot be read back, so `load(image, test="quiet")` makes them show themselves. With the net stopped it places tokens, takes a step and compares `MARK`, `FIRED` and other registers with the model's answers, which are in the image. Where a row waits, the net runs until a row fires and a breakpoint stops it. A failure raises `PetriError` and leaves the chip reset, without tokens. After a pass the chip is as a load without the test leaves it.

- `"quiet"` moves no output of a correctly loaded chip. It does reset the chip twice more, so `uo_out[6:0]` go to their reset level again. If a row is wrong, a pin may move.
- `"pins"` adds steps that move outputs and pull pins 0-7 low. A row's pin actions cannot be tested without moving pins, so it is your choice: first disconnect whatever must not see it.
- Inputs must hold still. Steps that need another input level are skipped and counted. Hold the input at that level and load again to run them.

**How much it catches.** In the Python model, every stored row bit was flipped, one at a time, with the inputs at rest. The rows of the chip hold 5,264 bits. The table leaves out harmless flips, 1,248 to 3,694 of them depending on the net: those that cannot change what the row does in any state. Examples are an output place of a row that has no input place and so never fires, or the pin number of an unused pin guard. No test could see them, and they do no harm.

| Net | Flips that matter | `quiet` | `pins` | `pins`, the net's own rows only | Adds to a 26 ms load |
|---|---|---|---|---|---|
| `i2c_ctrl` | 2466 | 87.8% | 99.8% | 99.6% | 83 / 184 ms |
| `uart_tx` | 1570 | 86.3% | 99.7% | 98.8% | 18 / 45 ms |
| `two_senders` | 1860 | 76.9% | 99.6% | 99.2% | 24 / 98 ms |
| `i2c_ctrl_rw` | 3786 | 88.1% | 99.4% | 99.6% | 184 / 371 ms |
| `spi_ctrl` | 1761 | 85.9% | 98.4% | 99.4% | 47 / 82 ms |
| `ws2812` | 1948 | 87.0% | 98.0% | 97.3% | 52 / 102 ms |
| `i2c_timeout` | 2841 | 73.4% | 97.5% | 96.8% | 98 / 233 ms |
| `onewire_reset` | 1666 | 82.3% | 94.6% | 88.9% | 18 / 40 ms |
| `drums` | 2250 | 54.0% | 93.1% | 92.1% | 27 / 129 ms |
| `four` | 3772 | 65.3% | 86.0% | 85.7% | 142 / 388 ms |
| `gpib_talker` | 1974 | 83.9% | 85.6% | 78.2% | 53 / 83 ms |
| `token_ring` | 1840 | 61.2% | 85.0% | 75.6% | 18 / 75 ms |
| `bridge_uart_spi` | 2291 | 65.6% | 75.4% | 64.1% | 60 / 102 ms |
| `railway` | 2159 | 57.8% | 71.0% | 54.0% | 37 / 93 ms |
| `uart_rx` | 1810 | 69.4% | 69.7% | 33.1% | 12 / 23 ms |
| `spi_dev` | 1906 | 57.3% | 64.0% | 29.3% | 11 / 26 ms |
| `modbus_rx` | 2237 | 52.2% | 52.6% | 25.6% | 33 / 48 ms |
| `i2c_referee_36` | 3903 | 16.5% | 22.0% | 19.4% | 36 / 58 ms |
| `i2c_referee` | 4016 | 14.2% | 19.5% | 18.3% | 29 / 52 ms |

The last column is time on the wire at 250 kHz, `quiet` / `pins`. MicroPython's own time comes on top and is not measured. `host/tests/flips.py` makes the table.

On the chip's Verilog, through the SPI pins, a sample of 75 wrong bits in five nets went as on the model: 60 picked from the caught ones were caught, 15 picked from the others were not (`host/tests/rtl_safe.py`).

**What it cannot catch**

- **Rows that wait for an edge on a pin** never fire here. That is most of `i2c_referee` and much of `spi_dev` and `modbus_rx`.
- **Rows that look at pins 12-14**, which carry the host's own SPI, as in `token_ring`.
- **Rows that wait for an input level that is not there.** With each input held at its other level as well, `uart_rx` reaches 93.0%, `four` 96.4%, `railway` 97.8% and `modbus_rx` 76.4%.
- **The length of some waits.** The test times a long wait with a shorter one from the same net. If none fits, a wrong length goes unseen, as in `drums`.
- **Guards on a counter or channel the net does not use**, and a stray place on an unused row that a real row always beats. As a rule these do nothing in that net either.
- **Counter reload values.** The chip cannot show them until a row uses them, and the test uses its own.
- Two wrong bits at once were not measured.

**Not run:** checked images and the self-test have not run under MicroPython or on hardware. The recorded SPI traffic replays under CPython.

**Tests:** `PYTHONPATH=sw python3 -m pytest -q host/tests/test_petrichip.py host/tests/test_safe_load.py`. `host/tests/mutants.py` breaks the library on purpose to prove the tests notice. `host/tests/rtl_host.py` runs it on the Verilog, and `rtl_safe.py` runs the self-test there with a sample of wrong bits. `host/tests/record.py` and `replay.py` are the MicroPython check.
