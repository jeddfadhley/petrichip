`default_nettype none
`timescale 1ns / 1ps
// The shipped top level on a board: pull-ups on the eight two-way pins, one
// register per outside driver, and a recorder. Every clock (falling edge) the
// levels on the pins are compared with the last ones and written on a change:
// bits 7:0 = pins 0-7 (wire level), 14:8 = outputs 8-14, 23:16 = inputs 8-15.
module tb ();
  reg clk = 0, rst_n = 0;
  reg h_cs = 1, h_sck = 0, h_mosi = 0;      // host SPI (inputs 12, 13, 14)
  reg i8 = 1, i9 = 1, i10 = 1, i11 = 1, i15 = 1;
  reg x0 = 1, x1 = 1, x2 = 1, x3 = 1;       // outside pull-downs on pins 0-3
  reg m_scl = 1, m_sda = 1, s_scl = 1, s_sda = 1;  // an outside I2C bus on 8, 9
  wire [7:0] uo, uio_out, uio_oe;
  wire b_scl = m_scl & s_scl, b_sda = m_sda & s_sda;
  wire [7:0] ui = {i15, h_mosi, h_sck, h_cs, i11, i10, i9 & b_sda, i8 & b_scl};
  wire [7:0] w = (uio_out | ~uio_oe) & {4'hF, x3, x2, x1, x0};
  wire scl = w[0], sda = w[1], miso2 = w[2], dq = w[3];
  wire o8 = uo[0], o9 = uo[1], sck = uo[2], mosi = uo[3], cs12 = uo[4], h_miso = uo[7];

  always #10 clk = ~clk;                    // 50 MHz

  tt_um_petrichip dut (.ui_in(ui), .uo_out(uo), .uio_in(w), .uio_out(uio_out),
                       .uio_oe(uio_oe), .ena(1'b1), .clk(clk), .rst_n(rst_n));

  reg rec = 0;
  integer fd = 0, n = 0;
  reg [23:0] last = 24'hx;
  wire [23:0] now = {ui, 1'b0, uo[6:0], w};
  reg [2047:0] name;
  initial if ($value$plusargs("trace=%s", name)) fd = $fopen(name, "w");
  always @(negedge clk) if (rec) begin
    if (now !== last) $fwrite(fd, "%0d %h\n", n, now);
    last = now;
    n = n + 1;
  end
endmodule
