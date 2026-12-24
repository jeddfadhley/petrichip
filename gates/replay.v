`timescale 1ns/1ps
// Plays a recorded run (vectors.py) into a netlist and compares all 24 output pads on every clock.
//   +vec=FILE +period=NS +n=CLOCKS(0 = all)
//   inputs change 4 ns after the rising edge at the clock pad and outputs are read 4 ns before the
//   next one (the layout's input and output delay constraints); both shrink with a shorter period.
// At the end: the latest any output pad moved after a rising edge at the clock pad.
// Also prints every edge of protocol pin 8 (uo_out[0], the UART line) as a clock number.
module replay;
  reg clk = 0, rst_n = 0; reg [7:0] ui = 8'h10, uio = 0; wire [7:0] uo, uo_, oe;
  tt_um_petrichip dut (.clk(clk), .rst_n(rst_n), .ena(1'b1), .ui_in(ui), .uio_in(uio),
                       .uo_out(uo), .uio_out(uo_), .uio_oe(oe));
`ifdef SDF
  initial $sdf_annotate(`SDF, dut);
`endif
  reg [8*200:1] file; real period; integer f, n, max, bad = 0, c, last = -1; reg [16:0] in, nxt; reg [23:0] want, w2;
  reg u = 0; real rise = 0, settle = 0;
  always @(uo or uo_ or oe) if (n > 20 && $realtime - rise > settle) settle = $realtime - rise;
  initial begin
    if (!$value$plusargs("period=%f", period)) period = 20.0;
    if (!$value$plusargs("n=%d", max)) max = 0;
    if (!$value$plusargs("vec=%s", file)) $finish;
    f = $fopen(file, "r"); n = 0;
    c = $fscanf(f, "%h %h", in, want); {rst_n, ui, uio} = in;
    #(period);
    while (c == 2 && (max == 0 || n < max)) begin
      clk = 1; rise = $realtime; c = $fscanf(f, "%h %h", nxt, w2);
      #(period * 0.2) if (c == 2) {rst_n, ui, uio} = nxt;
      #(period * 0.3) clk = 0;
      #(period * 0.3);
      if ({uo, uo_, oe} !== want) begin
        bad = bad + 1; if (bad <= 5) $display("clock %0d: pads %h, RTL %h", n, {uo, uo_, oe}, want); end
      if (uo[0] !== u) begin $display("pin 8 -> %b at clock %0d (+%0d)", uo[0], n, n - last); last = n; u = uo[0]; end
      #(period * 0.2) n = n + 1; want = w2;
    end
    $display("%0s: %0d clocks of %0.2f ns, %0d with a pad different from the RTL", file, n, period, bad);
    $display("%0s: latest pad change %0.3f ns after the clock pad rises", file, settle);
    $finish;
  end
endmodule
