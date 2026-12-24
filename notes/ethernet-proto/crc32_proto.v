// Area prototypes for notes/ETHERNET.md section 3, in the style of
// notes/ideas-proto/proto.v. Not chip RTL.

// CRC-32 (802.3, reflected, fixed polynomial) that takes one di-bit per
// enable (RMII order: d[0] first) and can shift itself out two bits at a
// time, inverted, as the FCS. This is the least a 10 Mbit RMII lane pair needs.
module p_crc32_dibit (
  input clk, input clr, en, send, input [1:0] d,
  output [1:0] fcs, output ok);
  reg [31:0] crc;
  function [31:0] step(input [31:0] c, input b);
    step = (c >> 1) ^ ({32{c[0] ^ b}} & 32'hEDB88320);
  endfunction
  assign fcs = ~crc[1:0];
  assign ok = crc == 32'hDEBB20E3;          // residue after a good frame + FCS
  always @(posedge clk) begin
    if (clr) crc <= 32'hFFFFFFFF;
    else if (en) crc <= send ? {2'b11, crc[31:2]} : step(step(crc, d[0]), d[1]);
  end
endmodule

// The same, one bit per enable (for scale against IDEAS item 9's 16-bit unit).
module p_crc32_bit (
  input clk, input clr, en, send, input d,
  output fcs, output ok);
  reg [31:0] crc;
  assign fcs = ~crc[0];
  assign ok = crc == 32'hDEBB20E3;
  always @(posedge clk) begin
    if (clr) crc <= 32'hFFFFFFFF;
    else if (en) crc <= send ? {1'b1, crc[31:1]}
                             : (crc >> 1) ^ ({32{crc[0] ^ d}} & 32'hEDB88320);
  end
endmodule

// A 64-byte frame buffer as plain flops (write port + read mux), for scale:
// what "the host cannot keep up, so store the frame" would cost.
module p_framebuf #(parameter N=64, A=6) (
  input clk, input we, input [A-1:0] wa, ra, input [7:0] wd, output [7:0] rd);
  reg [7:0] mem [0:N-1];
  assign rd = mem[ra];
  always @(posedge clk) if (we) mem[wa] <= wd;
endmodule
