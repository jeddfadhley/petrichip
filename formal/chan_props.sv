// One data channel (hw/src/channel.ml, or channel_br.ml with -DBR), checked on
// that module alone by formal/unit.sh, at the FIFO depth D of the real build.
// Every input is free (any action, host write, host pop, bridged byte and
// reset on any clock). The run starts in reset; BMC base case + k-induction
// is an unbounded proof.
//
// Two independent statements of FIFO order:
//   p_tx_order, p_rx_order   tag any one accepted byte, count how many bytes
//                            are ahead of it, and check that exactly that byte
//                            comes out when its turn comes
//   p_flags, p_rx_head, p_end  the module equals a plain queue model
//                            (SPEC 1.2/1.4/1.5 and sw/petri/model.py)
// h_* are lemmas (left out, NO_LEMMAS, when a mutant is run).
`default_nettype none
module chan_top (input wire clk, input wire clear, input wire clr_fault,
    input wire [15:0] lvl, input wire op_valid, input wire [1:0] op_mode,
    input wire cfg_we, input wire [15:0] host_data, input wire tx_push, input wire rx_pop,
    input wire peer_ok, input wire peer_accept, input wire br_in_valid,
    input wire [7:0] br_in_data);
`include "unit_cfg.vh"                       // D, AB = log2 D, CHW
  wire endbit, tx_empty, tx_full, rx_empty, rx_full, overrun;
  wire [7:0] rx_head, shreg;
  wire [CHW-1:0] cfg;
  wire [AB-1:0] tx_rp, tx_wp, rx_rp, rx_wp;
  wire [AB:0] tx_count, rx_count;

  wire [D*8-1:0] tx_mem, rx_mem;
`ifdef BR
  wire tx_accept, br_out_valid, drop;
  wire [7:0] br_out_data;
  wire [AB:0] tx_n, rx_n;
`endif
  `DUT dut (.clk(clk), .clear(clear), .clr_fault(clr_fault), .lvl(lvl),
      .op_valid(op_valid), .op_mode(op_mode), .cfg_we(cfg_we), .host_data(host_data),
      .tx_push(tx_push), .rx_pop(rx_pop), .endbit(endbit), .tx_empty(tx_empty),
      .tx_full(tx_full), .rx_empty(rx_empty), .rx_full(rx_full), .rx_head(rx_head),
      .overrun(overrun), .cfg(cfg),
`ifdef BR
      .peer_ok(peer_ok), .peer_accept(peer_accept), .br_in_valid(br_in_valid),
      .br_in_data(br_in_data), .tx_accept(tx_accept), .br_out_valid(br_out_valid),
      .br_out_data(br_out_data), .drop(drop), .tx_n(tx_n), .rx_n(rx_n),
`endif
`include "unit_mem.vh"
      .shreg(shreg), .tx_rp(tx_rp), .tx_wp(tx_wp), .rx_rp(rx_rp), .rx_wp(rx_wp),
      .tx_count(tx_count), .rx_count(rx_count));

  reg f_init = 1;
  always @(posedge clk) f_init <= 0;
  always @* if (f_init) assume (clear);

  // ------------------------------------------------------- the queue model
  reg [D*8-1:0] tq, rq;                      // entry 0 = next out
  reg [AB:0] tn, rn;
  reg [7:0] sr;
  reg [CHW-1:0] cf;
  reg ov;
  wire load = op_valid && op_mode == 1, shift = op_valid && op_mode == 2,
       push = op_valid && op_mode == 3;
`ifdef BR
  wire bridged = cf[5] && peer_ok;
  wire tin = tx_push || br_in_valid;         // a bridged byte beats a host byte
  wire [7:0] tin_d = br_in_valid ? br_in_data : host_data[7:0];
`else
  wire bridged = 0;
  wire tin = tx_push;
  wire [7:0] tin_d = host_data[7:0];
`endif
  wire tpop = load && tn != 0;               // LOAD pops first, then the push
  wire [AB:0] tleft = tn - tpop;
  wire tacc = tin && tleft < D;
  wire rin = push && !bridged;               // PUSH lands before the host's pop
  wire racc = rin && rn < D;
  wire rpop = rx_pop && rn != 0;
  wire inb = lvl[cf[3:0]];
`ifdef BR
  wire lost = (rin && rn >= D) || (push && bridged && !peer_accept);
`else
  wire lost = rin && rn >= D;
`endif
  reg [D*8-1:0] tq_n, rq_n;
  always @* begin
    tq_n = tpop ? tq >> 8 : tq;
    if (tacc) tq_n[tleft*8 +: 8] = tin_d;
    rq_n = rq;
    if (racc) rq_n[rn*8 +: 8] = sr;
    if (rpop) rq_n = rq_n >> 8;
  end
  always @(posedge clk or posedge clear)
    if (clear) begin tq <= 0; rq <= 0; tn <= 0; rn <= 0; sr <= 0; cf <= 0; ov <= 0; end
    else begin
      tq <= tq_n; rq <= rq_n;
      tn <= tleft + tacc; rn <= rn + racc - rpop;
      if (tpop) sr <= tq[7:0];
      else if (shift) sr <= cf[4] ? {sr[6:0], inb} : {inb, sr[7:1]};
      if (cfg_we) cf <= host_data[CHW-1:0];
      ov <= (ov || lost) && !clr_fault;
    end

  // ------------------------------------- tag any one accepted byte (free choice)
  (* anyseq *) wire tag_t, tag_r;
  reg tv, rv, tout;                          // tag live; the tagged TX byte was popped last clock
  reg [AB:0] ta, ra;                         // bytes ahead of it
  reg [7:0] td, rd;
  always @(posedge clk or posedge clear)
    if (clear) begin tv <= 0; rv <= 0; tout <= 0; ta <= 0; ra <= 0; td <= 0; rd <= 0; end
    else begin
      tout <= tv && tpop && ta == 0;
      if (tv) begin
        if (tpop) begin if (ta == 0) tv <= 0; else ta <= ta - 1'b1; end
      end else if (tag_t && tacc) begin tv <= 1; ta <= tleft; td <= tin_d; end
      if (rv) begin
        if (rpop) begin if (ra == 0) rv <= 0; else ra <= ra - 1'b1; end
      end else if (tag_r && racc) begin rv <= 1; ra <= rn - rpop; rd <= shreg; end
    end

  always @(posedge clk) if (!clear) begin
    // the byte LOAD puts in the shift register is the tagged one, in its turn
    if (tout) p_tx_order: assert (shreg == td);
    // the byte the host reads (and pops) is the tagged one, in its turn
    if (rv && ra == 0) p_rx_order: assert (!rx_empty && rx_head == rd);
    p_rx_head: assert (rx_head == (rn != 0 ? rq[7:0] : 8'h0));       // 0 when empty
    p_flags: assert (tx_empty == (tn == 0) && tx_full == (tn == D)
                     && rx_empty == (rn == 0) && rx_full == (rn == D));
    p_ovr: assert (overrun == ov);
    p_cfg: assert (cfg == cf);
    p_end: assert (shreg == sr && endbit == (cf[4] ? sr[7] : sr[0]));
`ifdef BR
    p_bridge: assert (br_out_valid == (push && bridged) && (!br_out_valid || br_out_data == sr)
                      && tx_accept == (tleft < D) && drop == lost);
    p_counts: assert (tx_n == tn && rx_n == rn);
`endif
`ifndef NO_LEMMAS
    h_cnt: assert (tn <= D && rn <= D && tx_count == tn && rx_count == rn);
    h_ptr: assert (tx_wp == ((tx_rp + tn) & (D-1)) && rx_wp == ((rx_rp + rn) & (D-1)));
    h_mem: assert (ok_mem);
    h_tag: assert ((!tv || (ta < tn && tq[ta*8 +: 8] == td))
                   && (!rv || (ra < rn && rq[ra*8 +: 8] == rd)));
`endif
  end
  reg ok_mem;                                // the ring buffer holds the queue
  integer i;
  always @* begin
    ok_mem = 1;
    for (i = 0; i < D; i = i + 1) begin
      if (i < tn && tq[i*8 +: 8] != tx_mem[((tx_rp + i) & (D-1))*8 +: 8]) ok_mem = 0;
      if (i < rn && rq[i*8 +: 8] != rx_mem[((rx_rp + i) & (D-1))*8 +: 8]) ok_mem = 0;
    end
  end

`ifdef COVER
  always @(posedge clk) if (!clear) begin
    c_tx_last: cover (tout && td == 8'hA5);
    c_rx_wrap: cover (rv && ra == 0 && rx_rp == D-1 && rd == 8'h5A);   // past a pointer wrap soon
    c_tx_full_swap: cover (tn == D && load && tacc);                   // push into a full FIFO as LOAD pops
    c_rx_drop: cover (lost);
  end
`endif
endmodule
