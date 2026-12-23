/*
 * Copyright (c) 2026 Jedd Fadhley
 * SPDX-License-Identifier: Apache-2.0
 */

`default_nettype none

// Stand-in for petrichip_core until hw/ (Hardcaml) generates
// src/petrichip_core.v. Same ports as the planned core; every output tied
// off (MISO low, all pins released), so the flow and the tests run today.
// Delete this file from info.yaml and test/Makefile once the core exists.

module petrichip_core (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        spi_sck,
    input  wire        spi_cs_n,
    input  wire        spi_mosi,
    output wire        spi_miso,
    input  wire [15:0] pins_in,
    output wire [15:0] pins_out,
    output wire [15:0] pins_oe
);

  assign spi_miso = 1'b0;
  assign pins_out = 16'h0000;
  assign pins_oe  = 16'h0000;

  wire _unused = &{clk, rst_n, spi_sck, spi_cs_n, spi_mosi, pins_in, 1'b0};

endmodule
