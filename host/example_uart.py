"""Send bytes out of one UART pin and read them back on another.

On the board: wire uo_out[0] to ui_in[1], copy petrichip.py, this file and
images/uart.bin across. On a PC it runs on the model: python3 host/example_uart.py"""
import sys

from petrichip import Chip


def main(chip, image="uart.bin"):
    with open(image, "rb") as f:
        chip.load(f.read())
    chip.start()
    chip.write(0, b"hello")                             # uart_tx, 115200 baud at 50 MHz
    got = chip.read(1, 5)                               # uart_rx
    print("received", got, "faults", chip.faults())
    return got


if __name__ == "__main__":
    if sys.implementation.name == "micropython":
        from petrichip import BoardSpi
        main(Chip(BoardSpi()))
    else:
        from model_transport import ModelTransport, wires
        main(Chip(ModelTransport(wires({9: 8}))), __file__[:-len("example_uart.py")] + "images/uart.bin")
