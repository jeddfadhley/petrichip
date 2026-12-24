`timescale 1ns/1ps
// The RTL with a recorder. cocotb (vectors.py) drives it.
module record;
  reg clk, rst_n, ena, go = 0; reg [7:0] ui_in, uio_in; wire [7:0] uo_out, uio_out, uio_oe;
  reg [255:0] name; reg [16:0] in; integer f = 0;
  tt_um_petrichip dut (.clk(clk), .rst_n(rst_n), .ena(ena), .ui_in(ui_in), .uio_in(uio_in),
                       .uo_out(uo_out), .uio_out(uio_out), .uio_oe(uio_oe));
  always @(posedge go) f = $fopen($sformatf("%0s.vec", name), "w");
  always @(negedge go) if (f != 0) begin $fclose(f); f = 0; end
  always @(posedge clk) if (f != 0) begin
    in = {rst_n, ui_in, uio_in};
    #9 if (f != 0) $fdisplay(f, "%h %h", in, {uo_out, uio_out, uio_oe});
  end
endmodule
