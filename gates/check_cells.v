`timescale 1ns/1ps
// Does the simulator apply SDF path, wire and (negative) setup/hold numbers to the PDK's flop and latch?
// check_cells.sdf: buffer 4.3 ns, wire 0.5 ns, flop setup 0.3 ns and hold -0.1 ns, latch setup 0.3, hold -0.1.
module cells2(input clk, d, r, g, output q, l, q2);
  wire w;
  sg13cmos5l_buf_1 b (.A(d), .X(w));
  sg13cmos5l_dfrbpq_1 f (.CLK(clk), .D(w), .RESET_B(r), .Q(q));
  sg13cmos5l_dfrbpq_1 k (.CLK(clk), .D(d), .RESET_B(1'b1), .Q(q2));   // hold +0.2 ns
  sg13cmos5l_dlhq_1 h (.GATE(g), .D(d), .Q(l));
endmodule
module check_cells;
  reg clk = 0, d = 0, r = 0, g = 0; wire q, l, q2; cells2 u (clk, d, r, g, q, l, q2);
  initial begin
    $sdf_annotate("check_cells.sdf", u);
    #10 r = 1; g = 1; #10 g = 0; #10;
    $display("A: D arrives 0.4 ns before CLK (setup 0.3): no message, Q goes high 0.5 ns after CLK");
    d = 1; #5.2 clk = 1; #0.4 $display("  +0.4 q=%b (want 0)", q); #0.2 $display("  +0.6 q=%b (want 1)", q);
    #10 clk = 0; #10;
    $display("B: D arrives 0.2 ns before CLK: a setup message and Q unknown");
    d = 0; #5.0 clk = 1; #2 $display("  q=%b (want x)", q);
    #10 clk = 0; #10 clk = 1; #10 clk = 0; #10;
    $display("C: D moves 0.05 ns before CLK, inside setup: a setup message");
    d = 1; #4.85 clk = 1; #2 $display("  q=%b", q); #10 clk = 0; #10 clk = 1; #10 clk = 0; #10;
    $display("D: latch D moves 0.2 ns before GATE falls: a setup message, latch unknown");
    g = 1; #10 d = 0; #0.2 g = 0; #2 $display("  l=%b (want x)", l);
    #10 g = 1; #10 g = 0; #10;
    $display("E: latch D moves 0.05 ns after GATE falls (hold -0.1, run as +0.1): a hold message, stricter than the library");
    #10 g = 1; #10 g = 0; #0.05 d = 1; #10 $display("  l=%b", l);
    $display("F: flop k's D moves 0.1 ns after CLK (hold +0.2): a hold message on u.k only");
    clk = 1; #0.1 d = 0; #2 $display("  q2=%b (want x)", q2); #10 clk = 0; #10;
    $display("G: reset of u.f released 0.1 ns before CLK (recovery 0.3): a recovery message"); $display("   (CVC runs $removal in the same direction, so with a positive number it speaks up here too)");
    r = 0; #10 r = 1; #0.1 clk = 1; #10 clk = 0; #10;
    $display("H: reset of u.f released 0.1 ns after CLK (removal 0.2): should give a removal message; CVC gives none");
    r = 0; #10 clk = 1; #0.1 r = 1; #10 clk = 0; #10;
    $finish;
  end
endmodule
