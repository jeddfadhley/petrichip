// Lane L area prototypes. Not chip RTL: each module is the smallest circuit
// that would implement one candidate in notes/IDEAS.md, synthesised alone
// (synth.sh) against the IHP SG13CMOS5L typical library to get a cost.
// Inputs/outputs are left as ports so nothing is optimised away.

// One extra data channel: W-bit shift register, D-deep TX and RX FIFOs.
module p_chan #(parameter W=8, D=8, A=3) (
  input clk, rst_n, input load, shift, push, msb, din,
  input host_wr, host_rd, input [W-1:0] host_d,
  output [W-1:0] host_q, output endbit, tx_empty, rx_full, output reg ovr);
  reg [W-1:0] sr, tx[0:D-1], rx[0:D-1];
  reg [A:0] twp, trp, rwp, rrp;
  assign tx_empty = twp == trp;
  assign rx_full = (rwp[A-1:0] == rrp[A-1:0]) && (rwp[A] != rrp[A]);
  assign endbit = msb ? sr[W-1] : sr[0];
  assign host_q = rx[rrp[A-1:0]];
  always @(posedge clk) begin
    if (host_wr) tx[twp[A-1:0]] <= host_d;
    if (push && !rx_full) rx[rwp[A-1:0]] <= sr;
    if (load) sr <= tx[trp[A-1:0]];
    else if (shift) sr <= msb ? {sr[W-2:0], din} : {din, sr[W-1:1]};
    if (!rst_n) begin twp<=0; trp<=0; rwp<=0; rrp<=0; ovr<=0; end
    else begin
      if (host_wr) twp <= twp+1;
      if (load && !tx_empty) trp <= trp+1;
      if (push && !rx_full) rwp <= rwp+1;
      if (push && rx_full) ovr <= 1;
      if (host_rd && rwp != rrp) rrp <= rrp+1;
    end
  end
endmodule

// One counter with reload. INC=1 adds an increment action (counted place).
module p_counter #(parameter INC=0) (
  input clk, input reload, dec, inc, host_wr, input [7:0] host_d,
  output reg [7:0] v, output zero);
  reg [7:0] rld;
  assign zero = v == 0;
  always @(posedge clk) begin
    if (host_wr) rld <= host_d;
    if (reload) v <= rld;
    else if (dec) v <= v - 8'd1;
    else if (INC && inc) v <= v + 8'd1;
  end
endmodule

// Bit-serial CRC, up to 16 bits, programmable polynomial and width mask.
module p_crc (
  input clk, input clr, en, bit_in, host_wr, input [15:0] host_d,
  output reg [15:0] crc, output crc_zero);
  reg [15:0] poly;
  wire fb = crc[15] ^ bit_in;
  assign crc_zero = crc == 0;
  always @(posedge clk) begin
    if (host_wr) poly <= host_d;
    if (clr) crc <= 0;
    else if (en) crc <= {crc[14:0], 1'b0} ^ ({16{fb}} & poly);
  end
endmodule

// Firing recorder: N entries of {multi, row[5:0], dt[8:0]}. Logs the lowest
// fired row each clock something fires; dt = clocks since last entry (sat).
module p_recorder #(parameter R=48, N=32, A=5) (
  input clk, rst_n, input run, input [R-1:0] fired, input host_rd,
  output [15:0] host_q, output full);
  reg [15:0] mem[0:N-1];
  reg [A:0] wp, rp;
  reg [8:0] dt;
  reg [5:0] idx; reg any, multi;
  integer i;
  always @* begin
    idx = 0; any = 0; multi = 0;
    for (i = R-1; i >= 0; i = i-1) if (fired[i]) begin multi = any; idx = i[5:0]; any = 1; end
  end
  assign full = wp[A] != rp[A] && wp[A-1:0] == rp[A-1:0];
  assign host_q = mem[rp[A-1:0]];
  always @(posedge clk) begin
    if (run && any && !full) mem[wp[A-1:0]] <= {multi, idx, dt};
    if (!rst_n) begin wp<=0; rp<=0; dt<=0; end
    else begin
      if (run && any && !full) begin wp <= wp+1; dt <= 0; end
      else if (run && dt != 9'h1ff) dt <= dt+1;
      if (host_rd && wp != rp) rp <= rp+1;
    end
  end
endmodule

// Breakpoint: halt when any masked place is marked, or any masked row fires.
module p_break #(parameter P=32, R=48) (
  input clk, input [P-1:0] mark, input [R-1:0] fired,
  input [3:0] host_wr, input [15:0] host_d, output halt_req);
  reg [P-1:0] pm; reg [R-1:0] rm;
  always @(posedge clk) begin
    if (host_wr[0]) pm[15:0] <= host_d;
    if (host_wr[1]) pm[31:16] <= host_d;
    if (host_wr[2]) rm[15:0] <= host_d;
    if (host_wr[3]) rm[47:16] <= {host_d, host_d};
  end
  assign halt_req = |(mark & pm) | |(fired & rm);
endmodule

// Referee: M mutex masks; fault if two or more masked places are marked.
module p_referee #(parameter P=32, M=4) (
  input clk, input [P-1:0] mark, input [2*M-1:0] host_wr, input [15:0] host_d,
  output reg [M-1:0] viol);
  reg [P-1:0] mask[0:M-1];
  integer m, i, w; reg one, two;
  always @(posedge clk)
    for (w = 0; w < M; w = w+1) begin
      if (host_wr[2*w]) mask[w][15:0] <= host_d;
      if (host_wr[2*w+1]) mask[w][31:16] <= host_d;
    end
  always @* for (m = 0; m < M; m = m+1) begin
    one = 0; two = 0;
    for (i = 0; i < P; i = i+1) if (mark[i] & mask[m][i]) begin two = two | one; one = 1; end
    viol[m] = two;
  end
endmodule

// First-fault capture: which row and which kind, frozen until cleared.
module p_faultcap #(parameter R=48) (
  input clk, rst_n, clr, input [R-1:0] culprit, input [1:0] kind,
  output reg [8:0] cap);
  reg [5:0] idx; reg any; integer i;
  always @* begin idx = 0; any = 0;
    for (i = R-1; i >= 0; i = i-1) if (culprit[i]) begin idx = i[5:0]; any = 1; end end
  always @(posedge clk)
    if (!rst_n || clr) cap <= 0; else if (any && !cap[8]) cap <= {1'b1, kind, idx};
endmodule

// Conflict resolution over the IN matrix. RR=0: lowest ready row wins.
// RR=1: direction flips after each resolved conflict (two-way prefix OR).
module p_conflict #(parameter P=32, R=48, RR=0) (
  input clk, input [P*R-1:0] in_m, input [R-1:0] ready, output reg [R-1:0] fire);
  reg dir; integer r, p;
  reg [P-1:0] lo[0:R], hi[0:R]; reg [R-1:0] blo, bhi;
  always @* begin
    lo[0] = 0; hi[R] = 0;
    for (r = 0; r < R; r = r+1) begin
      blo[r] = |(in_m[r*P +: P] & lo[r]);
      lo[r+1] = lo[r] | (in_m[r*P +: P] & {P{ready[r]}});
    end
    for (r = R-1; r >= 0; r = r-1) begin
      bhi[r] = |(in_m[r*P +: P] & hi[r+1]);
      hi[r] = hi[r+1] | (in_m[r*P +: P] & {P{ready[r]}});
    end
    fire = ready & ~((RR && dir) ? bhi : blo);
  end
  always @(posedge clk) if (RR && |(ready & (blo | bhi))) dir <= ~dir;
endmodule

// Row enable mask (live patch): one bit per row gating ready.
module p_rowen #(parameter R=48) (
  input clk, input [2:0] host_wr, input [15:0] host_d, input [R-1:0] ready,
  output [R-1:0] ready_g);
  reg [R-1:0] en;
  always @(posedge clk) begin
    if (host_wr[0]) en[15:0] <= host_d;
    if (host_wr[1]) en[31:16] <= host_d;
    if (host_wr[2]) en[47:32] <= host_d;
  end
  assign ready_g = ready & en;
endmodule

// Bridge + counter capture: TX FIFO write data chosen from host, another
// channel's shift register (bridge) or a counter value (pulse-width capture).
module p_bridge #(parameter C=8) (
  input [7:0] host_d, peer_sr, input [8*C-1:0] cnt, input [2:0] csel,
  input [1:0] sel, output [7:0] q);
  assign q = sel == 0 ? host_d : sel == 1 ? peer_sr : cnt[8*csel +: 8];
endmodule
