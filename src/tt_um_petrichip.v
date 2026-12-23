/*
 * Copyright (c) 2026 Jedd Fadhley
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// PetriChip: Tiny Tapeout pin wrapper (hand-written). All logic lives in
// petrichip_core, generated from Hardcaml (hw/, `make verilog`).
//
// Pins (same host pins as Chronium's loader):
//   ui_in[4] host CS_N, ui_in[5] host SCK, ui_in[6] host MOSI, uo_out[7] host MISO
//   uio[7:0]    protocol pins 0-7 (bidirectional)
//   uo_out[6:0] protocol pins 8-14 (outputs)
//   ui_in[7:0]  protocol pins 8-15 (inputs; bits 4-6 are also the host SPI)
// The core sees all 16 pins; pins 8-15 have no output enable at the pad, and
// pin 15 has no output at all.

module tt_um_petrichip (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock
    input  wire       rst_n     // reset_n - low to reset
);

  wire        spi_miso;
  wire [15:0] pins_out, pins_oe;

  petrichip_core u_core (
      .clk      (clk),
      .rst_n    (rst_n),
      .spi_sck  (ui_in[5]),
      .spi_cs_n (ui_in[4]),
      .spi_mosi (ui_in[6]),
      .spi_miso (spi_miso),
      .pins_in  ({ui_in, uio_in}),
      .pins_out (pins_out),
      .pins_oe  (pins_oe)
  );

  assign uo_out  = {spi_miso, pins_out[14:8]};
  assign uio_out = pins_out[7:0];
  assign uio_oe  = pins_oe[7:0];

  wire _unused = &{ena, pins_out[15], pins_oe[15:8], 1'b0};

endmodule
