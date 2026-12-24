// Two-state stand-ins for the PDK's table primitives; same port order.
module ihp_mux2 (output z, input a, b, s);
  assign z = s ? b : a;
endmodule
module ihp_mux4 (output z, input a, b, c, d, s0, s1);
  assign z = s1 ? (s0 ? d : c) : (s0 ? b : a);
endmodule
module ihp_dff_r (output reg q, input v, clk, d, r, xcr);
  always @(posedge clk or posedge r) if (r) q <= 1'b0; else q <= d;
endmodule
module ihp_latch (output reg q, input v, clk, d);
  always_latch if (clk) q = d;
endmodule
