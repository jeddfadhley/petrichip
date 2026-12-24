"""Program text published by Raspberry Pi, used to check pio.py.

From pico-examples (Copyright (c) 2020 Raspberry Pi (Trading) Ltd.,
SPDX-License-Identifier: BSD-3-Clause), comments removed. The licence text is in
LICENSE-pico-examples.txt, a copy of that repository's LICENSE.TXT. The same
programs are in the RP2350 datasheet, section 11.6."""

SQUAREWAVE_WRAP = """
    set pindirs, 1
.wrap_target
    set pins, 1 [1]
    set pins, 0 [1]
.wrap
"""
SQUAREWAVE_WRAP_HEX = [0xE081, 0xE101, 0xE100]            # datasheet 11.5.2

WS2812 = """
.side_set 1
.define T1 3
.define T2 3
.define T3 4
.wrap_target
bitloop:
    out x, 1       side 0 [T3 - 1]
    jmp !x do_zero side 1 [T1 - 1]
do_one:
    jmp  bitloop   side 1 [T2 - 1]
do_zero:
    nop            side 0 [T2 - 1]
.wrap
"""
WS2812_HEX = [0x6321, 0x1223, 0x1200, 0xA242]             # generated/ws2812.pio.h

WS2812_PARALLEL = """
.define T1 3
.define T2 3
.define T3 4
.wrap_target
    out x, 32
    mov pins, !null [T1-1]
    mov pins, x     [T2-1]
    mov pins, null  [T3-2]
.wrap
"""
WS2812_PARALLEL_HEX = [0x6020, 0xA20B, 0xA201, 0xA203]

UART_TX = """
.side_set 1 opt
    pull       side 1 [7]
    set x, 7   side 0 [7]
bitloop:
    out pins, 1
    jmp x-- bitloop   [6]
"""

UART_RX = """
start:
    wait 0 pin 0
    set x, 7    [10]
bitloop:
    in pins, 1
    jmp x-- bitloop [6]
    jmp pin good_stop
    irq 4 rel
    wait 1 pin 0
    jmp start
good_stop:
    push
"""

ADDITION = """
    pull
    mov x, ~osr
    pull
    mov y, osr
    jmp test
incr:
    jmp x-- test
test:
    jmp y-- incr
    mov isr, ~x
    push
"""
