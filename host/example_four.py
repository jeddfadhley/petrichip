"""nets/four.pn: UART send, UART receive, SPI and I2C running at once.

On the board: wire uo_out[0] to ui_in[1] (UART) and uo_out[3] to ui_in[7]
(SPI), add pull-ups on uio[0] and uio[1] (I2C), and copy petrichip.py, this
file and images/four.bin across. On a PC: python3 host/example_four.py"""
import sys

from petrichip import Chip

UART_TX, UART_RX, SPI, I2C = 0, 1, 2, 3                 # channel numbers in four.pn
I2C_ERR = 25                                            # printed by make_image.py


def main(chip, image="four.bin"):
    with open(image, "rb") as f:
        chip.load(f.read())
    chip.write(UART_TX, b"uart")                        # fill the FIFOs first, so that
    chip.write(SPI, b"spi!")                            # all three start on one clock
    chip.write(I2C, bytes([0x42 << 1, 0x55]))           # and no frame waits for a byte
    chip.start()
    spi = chip.read(SPI, 4)
    uart = chip.read(UART_RX, 4)
    print("UART", uart, "SPI", spi)
    nack = I2C_ERR in chip.tokens()                     # nobody at 0x42: a token marks it
    print("I2C", "no answer" if nack else "sent")
    chip.clear_tokens(I2C_ERR)                          # lets the next transfer start
    print("faults", chip.faults())
    return uart, spi, nack


if __name__ == "__main__":
    if sys.implementation.name == "micropython":
        from petrichip import BoardSpi
        main(Chip(BoardSpi()))
    else:
        from model_transport import ModelTransport, wires
        main(Chip(ModelTransport(wires({9: 8, 15: 11}))), __file__[:-len("example_four.py")] + "images/four.bin")
