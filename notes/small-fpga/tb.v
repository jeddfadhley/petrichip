// All four protocols at once through the host port, each against a peer written here.
//   iverilog -g2012 [-DCRC=1] [-DB=217] -o tb.vvp tb.v top.v fixed.v && vvp tb.vvp
// The peers keep PB clocks per bit, so a design built with another B must fail. Prints PASS or FAIL.
`timescale 1ns/1ps
`ifndef CRC
`define CRC 0
`endif
`ifndef B
`define B 434
`endif
`ifndef H
`define H 8
`define Q 125
`endif
`ifndef N
`define N 60
`endif
`ifndef PB
`define PB `B
`endif
module tb;
  localparam N = `N, PB = `PB;                 // bytes on each protocol
  reg clk = 0, rst_n = 0; always #10 clk = ~clk;
  reg hcs = 1, hck = 0, hdi = 0; wire hdo;
  reg urx = 1; wire utx, sck, mosi, cs_n; reg miso = 0;
  tri1 scl, sda; reg tscl = 0, tsda = 0;
  assign scl = tscl ? 1'b0 : 1'bz; assign sda = tsda ? 1'b0 : 1'bz;
`ifdef NETLIST
  top dut (
`else
  top #(.B(`B), .H(`H), .Q(`Q), .CRC(`CRC)) dut (
`endif
    .clk(clk), .rst_n(rst_n), .host_cs_n(hcs), .host_sck(hck), .host_mosi(hdi), .host_miso(hdo),
    .utx(utx), .urx(urx), .sck(sck), .mosi(mosi), .cs_n(cs_n), .miso(miso), .scl(scl), .sda(sda));

  integer bad = 0, seed = 7;
  task check(input ok, input [8*24-1:0] what, input integer k);
    if (ok !== 1'b1) begin bad = bad + 1; if (bad < 8) $display("  wrong: %0s, byte %0d", what, k); end
  endtask
  function [15:0] crc(input [15:0] c, input [7:0] d);   // CRC-16/MODBUS, most significant bit first form, reflected by hand
    reg [15:0] r; integer i;
    begin
      for (i = 0; i < 16; i = i + 1) r[i] = c[15 - i];
      for (i = 0; i < 8; i = i + 1) r = {r[14:0], 1'b0} ^ ((r[15] ^ d[i]) ? 16'h8005 : 16'h0);
      for (i = 0; i < 16; i = i + 1) crc[i] = r[15 - i];
    end
  endfunction

  reg [7:0] ua [0:N+1], ub [0:N+1], sa [0:N-1], sb [0:N-1], ia [0:N-1];   // UART out, in; SPI out, in; I2C out
  integer nu = 0, nr = 0, ns = 0, nsr = 0, ni = 0, i, k; reg [15:0] c, c2;
  localparam NU = N + 2 * `CRC;

  // UART: the receiver samples mid-bit; the sender starts at reset release and sends without pause
  reg [7:0] ur;
  always @(negedge utx) begin
    repeat (PB / 2) @(posedge clk); check(utx === 0, "uart start", nu);
    for (integer j = 0; j < 8; j = j + 1) begin repeat (PB) @(posedge clk); ur[j] = utx; end
    repeat (PB) @(posedge clk); check(utx === 1, "uart stop", nu);
    check(nu < NU && ur === ua[nu], "uart sent", nu); nu = nu + 1;
  end
  integer us;
  initial begin
    @(posedge rst_n); repeat (50) @(posedge clk);
    for (us = 0; us < NU; us = us + 1) begin
      urx = 0; repeat (PB) @(posedge clk);
      for (integer j = 0; j < 8; j = j + 1) begin urx = ub[us][j]; repeat (PB) @(posedge clk); end
      urx = 1; repeat (PB) @(posedge clk);
    end
  end
  // SPI device, mode 0
  reg [7:0] sr, so; integer sbit = 0;
  always @(negedge cs_n) begin sbit = 0; so = sb[ns]; miso = so[7]; end
  always @(posedge sck) begin sr = {sr[6:0], mosi}; sbit = sbit + 1;
    if (sbit == 8) begin check(ns < N && sr === sa[ns], "spi sent", ns); ns = ns + 1; sbit = 0; end end
  always @(negedge sck) if (!cs_n) begin if (sbit == 0) so = ns < N ? sb[ns] : 8'h00; else so = so << 1; miso = so[7]; end
  // I2C target: address 2A, stretches SCL after some bytes, refuses other addresses
  reg [7:0] ir; integer ibit = -1, icount = 0, starts = 0, stops = 0, nacks = 0; reg mine = 0;
  always @(negedge sda) if (scl === 1) begin ibit = 0; icount = 0; starts = starts + 1; end
  always @(posedge sda) if (scl === 1 && ibit >= 0) begin check(ibit == 1 || ibit == 0, "i2c stop place", ibit); ibit = -1; stops = stops + 1; end
  always @(posedge scl) if (ibit >= 0 && ibit < 8) begin ir = {ir[6:0], sda}; ibit = ibit + 1; end else if (ibit == 8) ibit = 9;
  always @(negedge scl) if (ibit == 8) begin
      if (icount == 0) begin mine = ir[7:1] == 7'h2A; if (!mine) nacks = nacks + 1; end
      else begin check(mine && ni < N && ir === ia[ni], "i2c sent", ni); ni = ni + 1; end
      icount = icount + 1; #100 tsda = mine;
      if (icount % 3 == 0) begin tscl = 1; #20000 tscl = 0; end
    end else if (ibit == 9) begin #100 tsda = 0; ibit = 0; end

  // host, SCK = clk / 8
  reg [7:0] st, x;
  task byte8(input [7:0] o, output [7:0] r);
    for (integer j = 7; j >= 0; j = j - 1) begin
      hdi = o[j]; repeat (4) @(negedge clk); hck = 1; r[j] = hdo; repeat (4) @(negedge clk); hck = 0;
    end
  endtask
  task cs(input v); begin repeat (4) @(negedge clk); hcs = v; repeat (4) @(negedge clk); end endtask
  task put(input [6:0] a, input [7:0] v); begin cs(0); byte8({1'b0, a}, st); byte8(v, x); cs(1); end endtask
  task get(input [6:0] a, output [7:0] v); begin cs(0); byte8({1'b1, a}, st); byte8(0, v); cs(1); end endtask

  integer pu, ps, pi, burst, four; reg [7:0] v; reg ended;
  always @(posedge clk) if (!cs_n && !utx && !urx && ibit >= 0) four = four + 1;   // clocks with all four busy
  initial begin
    c = 16'hFFFF; c2 = 16'hFFFF;
    for (i = 0; i < N; i = i + 1) begin
      ua[i] = $random(seed); ub[i] = $random(seed); sa[i] = $random(seed); sb[i] = $random(seed); ia[i] = $random(seed);
      if (i < 9) ua[i] = "1" + i;                // the CRC's published check: "123456789" gives 4B37
      c = crc(c, ua[i]); c2 = crc(c2, ub[i]);
      if (i == 8) check(c == 16'h4B37, "the bench's own CRC", 0);
    end
    {ua[N+1], ua[N]} = c; {ub[N+1], ub[N]} = c2;
    pu = 0; ps = 0; pi = 0; four = 0; ended = 0; burst = 0;
    repeat (5) @(negedge clk); rst_n = 1; repeat (5) @(negedge clk);
    k = 0;
    while ((nu < NU || nr < NU || nsr < N || ni < N) && k < 40000) begin
      k = k + 1; get(0, v); st = v;
      if (v[1]) begin get(2, x); check(nr < NU && x === ub[nr], "uart received", nr); nr = nr + 1; end
      if (v[0] && pu < N) begin put(2, ua[pu]); pu = pu + 1; end
      else if (v[0] && pu == N && !ended && `CRC) begin put(5, 1); ended = 1; end
      if (v[3]) begin get(3, x); check(nsr < N && x === sb[nsr], "spi received", nsr); nsr = nsr + 1; end
      if (v[2] && ps < N && ps - nsr < 4) begin put(3, sa[ps]); ps = ps + 1; end
      if (!v[5] && burst == 0 && pi < N) begin put(4, 8'h54); burst = 6; end   // address 2A, then 6 bytes
      else if (v[4] && burst > 0 && pi < N) begin put(4, ia[pi]); pi = pi + 1; burst = burst - 1; end
    end
    check(nu == NU && nr == NU && ns == N && nsr == N && ni == N, "bytes missing", k);
    get(1, v); check(v === 0, "error flags", v);
    if (`CRC) begin
      get(0, v); check(v[6] === 1, "receive CRC", 0);
      put(5, 2); get(0, v); check(v[6] === 0, "CRC restart", 0);
    end
    check(four > 1000, "all four at once", four);
    // errors: a refused I2C address, then a UART frame with no stop bit
    k = 1; while (k) begin get(0, v); k = v[5]; end
    put(4, 8'h30); repeat (30000) @(posedge clk); get(1, v); check(v === 8'h08 && nacks == 1, "i2c refusal", v);
    urx = 0; repeat (11 * PB) @(posedge clk); urx = 1; get(1, v); check(v === 8'h09, "uart frame error", v);
    put(1, 8'h09); get(1, v); check(v === 0, "flags cleared", v);
    $display("%0d UART out, %0d in, %0d SPI each way, %0d I2C in %0d transactions, all four busy on at least %0d clocks: %0d wrong", nu, nr, nsr, ni, starts, four, bad);
    $display("%0s", bad ? "FAIL" : "PASS"); $finish;
  end
  initial begin #60000000 $display("timeout: FAIL"); $finish; end
endmodule
