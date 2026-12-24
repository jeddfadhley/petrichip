// The stand-ins in udp_fast.v (renamed f_*) against the PDK's tables, 0/1 inputs, random order.
`timescale 1ns/10ps
module check_udp;
  reg [5:0] i = 0; reg clk = 0, d = 0, r = 1; integer n, bad = 0, seen = 0;
  wire a2, b2, a4, b4, af, bf, al, bl;
  ihp_mux2 (a2, i[0], i[1], i[2]);                f_mux2 u2 (b2, i[0], i[1], i[2]);
  ihp_mux4 (a4, i[0], i[1], i[2], i[3], i[4], i[5]); f_mux4 u4 (b4, i[0], i[1], i[2], i[3], i[4], i[5]);
  ihp_dff_r (af, 1'b0, clk, d, r, 1'b0);          f_dff_r uf (bf, 1'b0, clk, d, r, 1'b0);
  ihp_latch (al, 1'b0, clk, d);                   f_latch ul (bl, 1'b0, clk, d);
  initial begin
    #1 clk = 1; #1;
    for (n = 0; n < 200000; n = n + 1) begin
      if (n < 64) i = n; else i = $random;
      case ($random & 3) 0: r = ~r; 1: d = ~d; default: clk = ~clk; endcase
      #1 seen = seen + (af === 1'b1);
      if (a2 !== b2 || a4 !== b4 || af !== bf || al !== bl) bad = bad + 1;
    end
    $display("%0d input changes, flop high in %0d, differences %0d", n, seen, bad);
  end
endmodule
