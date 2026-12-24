// PetriChip formal properties. SPEC.md 1.3/1.4, with the choices
// SPEC leaves open taken from the executable model (sw/petri/model.py,
// netfmt.md section 5 "Timing"); differences are questions in
// notes/QUESTIONS-E.md.
//
// petri_props watches petrichip_core through probes: named internal signals
// that formal/run.sh turns into ports with yosys `expose` (formal/probes.map
// says which design wire each probe is). Sizes, the row layout and the
// register map come from build/<cfg>/petri_cfg.vh, generated from
// sw/petri/config.py by formal/gen_cfg.py.
//
// The configuration is FREE: there is no reset assumption, so every row word,
// marking, age, counter and FIFO starts at any value (cfg rows are never
// assumed), and the SPI decoder's state is free too, so any host write can
// land at any clock. Each property is a one-clock relation over the design's
// own registers, so BMC from that free state covers every reachable
// configuration and k-induction can prove it.
//
// Every next-state property compares a register after edge n with the value
// computed from the probes before edge n (exp_*), and uses the design's own
// enabled/ready/fire, so a bug in one stage fails that stage's property.
//
// Probe semantics (contract with the RTL; QUESTIONS-E.md Q2):
//   run_en        the engine steps at this edge (RUN or a pending STEP)
//   ctrl_run, step_pending, hof   CTRL state (RUN, STEP pending, HALT_ON_FAULT)
//   mark[P]       marking; cfg_row[R*RB]  stored row words, netfmt.md 3 layout
//   age[T*DW]     timed rows' age counters
//   enabled/ready/fire[R]  this clock's decisions; fired[R]  FIRED sticky
//   pin_s, pin_p  synchronised pin sample and the sample one clock earlier
//   pin_m         the synchroniser's first flop (only its reset value is checked)
//   pin_out, pin_oe  engine pin registers
//   cnt_val, cnt_rld  counters and reloads; ch_*  channel state
//   faults[1:0]   sticky {PINCLASH, OVERFLOW}
//   reg_we/reg_re/reg_addr/reg_wdata  decoded host access whose effect lands
//                 at this edge (one clock pulse per 16-bit word); a read's
//                 side effects land when its word has been clocked out
//   rd_word, rd_valid  the word that read returned (latched earlier) and, for
//                 a FIFO read, whether the RX FIFO was non-empty then: FIRED
//                 clears exactly the bits read, and an RX pop needs rd_valid
//   row_sel[SELB], row_ptr  ROW_SEL (8 bits, wraps) and the ROW_DATA word pointer
//   (rst_n here is the design's synchronised reset when probes.map maps it)
`default_nettype none
`define FLD(r, N) cfg_row[(r)*RB + O_``N +: W_``N]

module petri_props (clk, rst_n, pins_in, pins_out, pins_oe,
    run_en, ctrl_run, step_pending, hof, mark, cfg_row, age,
    enabled, ready, fire, fired, pin_s, pin_p, pin_out, pin_oe,
    cnt_val, cnt_rld, ch_sr, ch_tx_head, ch_cfg, ch_tx_n, ch_rx_n, ch_ovr, faults,
    reg_we, reg_re, reg_addr, reg_wdata, rd_word, rd_valid, row_sel, row_ptr,
    bp_place, bp_row, bp_flag, fault_info, start_up,
    cfg_wdata, cfg_trow, cfg_tword, cfg_arm, cfg_pulse, pin_m,
    ch_tx_mem, ch_rx_mem, ch_tx_rp, ch_tx_wp, ch_rx_rp, ch_rx_wp, ch_rx_head,
    rd_data, rd_load, spi_rw, spi_dp, spi_bit,
    spi_no_inc, spi_core, spi_port);
`include "petri_cfg.vh"
  input wire clk, rst_n;
  input wire [15:0] pins_in, pins_out, pins_oe;
  input wire run_en, ctrl_run, step_pending, hof;
  input wire [P-1:0] mark;
  input wire [R*RB-1:0] cfg_row;
  input wire [T*DW-1:0] age;
  input wire [R-1:0] enabled, ready, fire, fired;
  input wire [15:0] pin_s, pin_p, pin_out, pin_oe;
  input wire [NC*CW-1:0] cnt_val, cnt_rld;
  input wire [K*W-1:0] ch_sr, ch_tx_head;
  input wire [K*CHW-1:0] ch_cfg;
  input wire [K*NB-1:0] ch_tx_n, ch_rx_n;
  input wire [K-1:0] ch_ovr;
  input wire [1:0] faults;
  input wire reg_we, reg_re;
  input wire [6:0] reg_addr;
  input wire [15:0] reg_wdata;
  input wire [15:0] rd_word;
  input wire rd_valid;
  input wire [SELB-1:0] row_sel;
  input wire [RPB-1:0] row_ptr;
  input wire [P-1:0] bp_place;         // SPEC 1.5 (zeros without the feature)
  input wire [R-1:0] bp_row;
  input wire bp_flag;
  input wire [15:0] fault_info;
  input wire [1:0] start_up;           // start-high option: {second, first} clock out of reset seen
  input wire [15:0] cfg_wdata;         // latch config only (PETRI_LATCH_CFG), else zeros
  input wire [7:0] cfg_trow;
  input wire [RPB-1:0] cfg_tword;
  input wire cfg_arm, cfg_pulse;
  input wire [15:0] pin_m;             // first flop of the pin synchroniser (pin_s is the second)
  input wire [K*D*W-1:0] ch_tx_mem, ch_rx_mem;   // PETRI_HOST (every real core), else zeros
  input wire [K*AB-1:0] ch_tx_rp, ch_tx_wp, ch_rx_rp, ch_rx_wp;
  input wire [K*W-1:0] ch_rx_head;
  input wire [15:0] rd_data;                     // the read multiplexer's output at reg_addr
  input wire rd_load, spi_rw, spi_dp;            // read word latched now; SPI decoder: R/W, in data words
  input wire spi_no_inc;                         // the address does not auto-increment
  input wire [3:0] spi_core, spi_port;           // {MISO, MOSI, CS_N, SCK} at the decoder and at the core's ports
  input wire [3:0] spi_bit;                      // bit counter within the word

  localparam integer MB = 16 * MW;             // marking as whole words
  localparam integer FB = 16 * FW;

  // ---------------------------------------------------------------- decoding
  wire wr_ctrl = reg_we && reg_addr == A_CTRL;
  wire clr = wr_ctrl && reg_wdata[3];

  function automatic in_span(input [6:0] a, input integer base, input integer n);
    in_span = a >= base && a < base + n;
  endfunction

  // data bit of channel k (end bit: MSB if D_CFG bit 4, else LSB)
  function automatic dbit(input [K*W-1:0] sr, input [K*CHW-1:0] cfg, input integer k);
    dbit = cfg[k*CHW + 4] ? sr[k*W + W - 1] : sr[k*W];
  endfunction

  // SPEC 1.3b lean pins (model.lean_code / lean_apply): each acting slot is a
  // 3-bit code, a pin takes the OR of the codes acting on it
  function automatic [2:0] lcode(input [2:0] mode, input bit_);
    case (mode)
      1: lcode = 1; 2: lcode = 2; 3: lcode = 3;
      4: lcode = bit_ ? 3'd1 : 3'd2;
      5: lcode = 5;
      6: lcode = bit_ ? 3'd6 : 3'd2;
      default: lcode = 0;
    endcase
  endfunction

  // index of the lowest set bit, 0 if none (FAULT_INFO "where")
  function automatic [7:0] lowest(input [255:0] v);
    integer j;
    begin
      lowest = 0;
      for (j = 255; j >= 0; j = j - 1) if (v[j]) lowest = j;
    end
  endfunction

  reg [1:0] f_up;                    // clocks out of reset, up to 2 (start-high option); free at the start
  // ------------------------------------------- the reference step (pre-edge)
  reg [R-1:0] en_ref, rdy_ref, blk_ref, fire_ref;
  reg [P-1:0] cons, cons_all, prod, seen;
  reg ovf_ev, pc_ev;
  reg [15:0] claimed, po_n, poe_n;
  reg [NC-1:0] cclaim;
  reg [NC*CW-1:0] cnt_n, rld_n;
  reg [K-1:0] kclaim, ovr_n;
  reg [2*K-1:0] kmode;                 // winning DA mode per channel
  reg [K*W-1:0] sr_n;
  reg [K*CHW-1:0] cfgc_n;
  reg [K-1:0] pfull, bridged;          // per channel: a push found its FIFO full; TX fed by a bridge
  reg [47:0] lacc;                     // lean: ORed code per pin
  reg [P-1:0] ovf_pl;                  // FAULT_INFO: places where a token lands on a taken place
  reg [15:0] clash_pl;                 // FAULT_INFO: pins acted on twice
  reg bp_hit, flag_n;
  reg [P-1:0] bpp_n; reg [R-1:0] bpr_n;
  reg [15:0] fi_n, fi_cap;
  reg [255:0] fi_sel;
  reg [2:0] e;
  integer j;
  reg [K*NB-1:0] tx_nn, rx_nn;
  reg [MB-1:0] m_w;
  reg [P-1:0] mark_n;
  reg [FB-1:0] fclr;
  reg [R-1:0] fired_n;
  reg [1:0] faults_n;
  reg run_n, hof_n, step_n;
  reg [R*RB-1:0] cfg_n;
  reg [SELB-1:0] sel_n;
  reg [RPB-1:0] ptr_n;
  reg [T*DW-1:0] age_n;
  reg ok, b, bit_k, push_full;
  reg [3:0] pin;
  reg [2:0] mode;
  reg [NB-1:0] cnt_tmp;
  reg [P-1:0] mx;
  reg [RB-1:0] roww;
  integer r, u, s, c, k, idx, ch;
  // FIFO contents as queues: entry 0 is next out, entries past the count are 0
  reg [K*D*W-1:0] tq, rq, tq_n, rq_n;
  integer q1, q2;
  always @* begin
    tq = 0; rq = 0;
    for (q1 = 0; q1 < K; q1 = q1 + 1)
      for (q2 = 0; q2 < D; q2 = q2 + 1) begin
        if (q2 < ch_tx_n[q1*NB +: NB])
          tq[(q1*D + q2)*W +: W] = ch_tx_mem[(q1*D + ((ch_tx_rp[q1*AB +: AB] + q2) & (D-1)))*W +: W];
        if (q2 < ch_rx_n[q1*NB +: NB])
          rq[(q1*D + q2)*W +: W] = ch_rx_mem[(q1*D + ((ch_rx_rp[q1*AB +: AB] + q2) & (D-1)))*W +: W];
      end
  end

  always @* begin
    ok = 0; b = 0; pin = 0; mode = 0; push_full = 0; roww = 0; c = 0; ch = 0;
    mx = mark;
    // 1. enabled (SPEC 1.3.1; model._enabled)
    for (r = 0; r < R; r = r + 1) begin
      ok = `FLD(r, IN) != 0 && (`FLD(r, IN) & ~mark) == 0;
      if (`FLD(r, T0_VALID)) ok = ok && `FLD(r, T0_IDX) < P &&
          mx[`FLD(r, T0_IDX)] == !`FLD(r, T0_POL);
      if (`FLD(r, T1_VALID)) ok = ok && `FLD(r, T1_IDX) < P &&
          mx[`FLD(r, T1_IDX)] == !`FLD(r, T1_POL);
      for (s = 0; s < 2; s = s + 1) begin
        pin = s ? `FLD(r, PG1_PIN) : `FLD(r, PG0_PIN);
        mode = s ? `FLD(r, PG1_MODE) : `FLD(r, PG0_MODE);
        case (mode)
          0: ;
          1: ok = ok && pin_s[pin];
          2: ok = ok && !pin_s[pin];
          3: ok = ok && pin_s[pin] && !pin_p[pin];
          4: ok = ok && !pin_s[pin] && pin_p[pin];
          default: ok = 0;
        endcase
      end
      c = `FLD(r, CG_CTR);
      case (`FLD(r, CG_MODE))
        1: ok = ok && (c >= NC || cnt_val[c*CW +: CW] == 0);
        2: ok = ok && c < NC && cnt_val[c*CW +: CW] != 0;
        3: ok = 0;
        default: ;
      endcase
      ch = `FLD(r, DA_CHAN);
      if (`FLD(r, DG_MODE) != 0 || `FLD(r, DA_MODE) == 1) begin
        if (ch >= K) ok = 0;
        else begin
          b = dbit(ch_sr, ch_cfg, ch);
          if (`FLD(r, DG_MODE) == 1 && !b) ok = 0;
          if (`FLD(r, DG_MODE) == 2 && b) ok = 0;
          if (`FLD(r, DG_MODE) == 3 && ch_tx_n[ch*NB +: NB] != 0) ok = 0;
          if (`FLD(r, DA_MODE) == 1 && ch_tx_n[ch*NB +: NB] == 0) ok = 0;
        end
      end
      en_ref[r] = ok;
    end
    // 2. ready, from the design's enabled and ages
    for (r = 0; r < R; r = r + 1)
      if (r < T) rdy_ref[r] = enabled[r] && age[r*DW +: DW] == `FLD(r, DELAY);
      else rdy_ref[r] = enabled[r];
    // 3. conflict from the design's ready: one prefix OR of IN over ready rows
    seen = 0;
    for (r = 0; r < R; r = r + 1) begin
      blk_ref[r] = ready[r] && (`FLD(r, IN) & seen) != 0;
      if (ready[r]) seen = seen | `FLD(r, IN);
    end
    fire_ref = run_en ? (ready & ~blk_ref) : {R{1'b0}};
    // 4. step, from the design's fire
    cons = 0; prod = 0; ovf_ev = 0; pc_ev = 0; claimed = 0; cclaim = 0; kclaim = 0;
    kmode = 0;
    po_n = (SHI && f_up == 0) ? {1'b0, {7{pins_in[15]}}, 8'h00}   // first clock out of reset
         : (reg_we && reg_addr == A_PIN_OUT) ? reg_wdata : pin_out;
    poe_n = (reg_we && reg_addr == A_PIN_OE) ? reg_wdata : pin_oe;
    cnt_n = cnt_val; lacc = 0; ovf_pl = 0; clash_pl = 0;
    cons_all = 0;
    for (r = 0; r < R; r = r + 1) if (fire[r]) cons_all = cons_all | `FLD(r, IN);
    cons = cons_all;
    for (r = 0; r < R; r = r + 1) if (fire[r]) begin
      if (!LEAN && (prod & `FLD(r, OUT)) != 0) ovf_ev = 1;   // two rows, one place (not lean)
      ovf_pl = ovf_pl | (`FLD(r, OUT) & (LEAN ? (mark & ~cons_all) : ((mark & ~cons_all) | prod)));
      prod = prod | `FLD(r, OUT);
      ch = `FLD(r, DA_CHAN);
      b = ch < K ? dbit(ch_sr, ch_cfg, ch) : 1'b0;
      for (s = 0; s < 2; s = s + 1) begin               // pins: first action wins
        pin = s ? `FLD(r, PA1_PIN) : `FLD(r, PA0_PIN);
        mode = s ? `FLD(r, PA1_MODE) : `FLD(r, PA0_MODE);
        if (mode != 0 && LEAN) begin
          if (claimed[pin]) begin pc_ev = 1; clash_pl[pin] = 1; end
          claimed[pin] = 1;
          lacc[pin*3 +: 3] = lacc[pin*3 +: 3] | lcode(mode, b);
        end else if (mode != 0) begin
          if (claimed[pin]) begin pc_ev = 1; clash_pl[pin] = 1; end
          else begin
            claimed[pin] = 1;
            case (mode)
              1: begin po_n[pin] = 1; poe_n[pin] = 1; end
              2: begin po_n[pin] = 0; poe_n[pin] = 1; end
              3: begin po_n[pin] = !po_n[pin]; poe_n[pin] = 1; end
              4: begin po_n[pin] = b; poe_n[pin] = 1; end
              5: poe_n[pin] = 0;
              6: begin po_n[pin] = 0; poe_n[pin] = !b; end
              default: ;
            endcase
          end
        end
      end
      c = `FLD(r, CA_CTR);                             // counters: lowest row wins
      if (c < NC && (`FLD(r, CA_MODE) == 1 || `FLD(r, CA_MODE) == 2
                     || (CINC && `FLD(r, CA_MODE) == 3)) && !cclaim[c]) begin
        cclaim[c] = 1;
        cnt_n[c*CW +: CW] = `FLD(r, CA_MODE) == 1 ? cnt_rld[c*CW +: CW]
                          : `FLD(r, CA_MODE) == 3 ? cnt_val[c*CW +: CW] + 1'b1   // INC (SPEC 1.5)
                                                  : cnt_val[c*CW +: CW] - 1'b1;
      end
      if (ch < K && `FLD(r, DA_MODE) != 0 && !kclaim[ch]) begin   // channels: lowest wins
        kclaim[ch] = 1;
        kmode[ch*2 +: 2] = `FLD(r, DA_MODE);
      end
    end
    if ((prod & mark & ~cons) != 0) ovf_ev = 1;
    if (LEAN)                                          // lean: apply the ORed codes
      for (j = 0; j < 16; j = j + 1) begin
        e = lacc[j*3 +: 3];
        case (e)
          1: begin po_n[j] = 1; poe_n[j] = 1; end
          2: begin po_n[j] = 0; poe_n[j] = 1; end
          3: begin po_n[j] = !po_n[j]; poe_n[j] = 1; end
          5: poe_n[j] = 0;
          6, 7: begin po_n[j] = 0; poe_n[j] = 0; end
          default: ;
        endcase
      end
    // counters: host writes set reloads
    rld_n = cnt_rld;
    for (c = 0; c < NC; c = c + 1)
      if (reg_we && reg_addr == A_COUNTER + c) rld_n[c*CW +: CW] = reg_wdata[CW-1:0];
    // channels: engine first, then host FIFO ops (netfmt.md 5)
    // engine LOAD / SHIFT / PUSH first (a bridged PUSH after the partner's
    // LOAD pop, model.step), then host FIFO ops (netfmt.md 5)
    sr_n = ch_sr; cfgc_n = ch_cfg; ovr_n = ch_ovr; tx_nn = ch_tx_n; rx_nn = ch_rx_n;
    pfull = 0; bridged = 0; tq_n = tq; rq_n = rq;
    for (k = 0; k < K; k = k + 1)
      case (kmode[k*2 +: 2])
        1: if (ch_tx_n[k*NB +: NB] != 0) begin
             sr_n[k*W +: W] = ch_tx_head[k*W +: W];
             tx_nn[k*NB +: NB] = ch_tx_n[k*NB +: NB] - 1'b1;
             tq_n[k*D*W +: D*W] = tq[k*D*W +: D*W] >> W;
           end
        2: begin
             b = pin_s[ch_cfg[k*CHW +: 4]];
             sr_n[k*W +: W] = ch_cfg[k*CHW + 4] ? {ch_sr[k*W +: W-1], b}
                                                : {b, ch_sr[k*W + 1 +: W-1]};
           end
        3: if (!(BRIDGE && ch_cfg[k*CHW + CHW - 1] && (k ^ 1) < K)) begin
             if (ch_rx_n[k*NB +: NB] < D) begin
               rx_nn[k*NB +: NB] = ch_rx_n[k*NB +: NB] + 1'b1;
               rq_n[(k*D + ch_rx_n[k*NB +: NB])*W +: W] = ch_sr[k*W +: W];
             end else pfull[k] = 1;
           end
        default: ;
      endcase
    for (k = 0; k < K; k = k + 1)                    // SPEC 1.5 bridge: into k^1's TX FIFO
      if (kmode[k*2 +: 2] == 3 && BRIDGE && ch_cfg[k*CHW + CHW - 1] && (k ^ 1) < K) begin
        bridged[k ^ 1] = 1;
        if (tx_nn[(k ^ 1)*NB +: NB] < D) begin
          tq_n[((k ^ 1)*D + tx_nn[(k ^ 1)*NB +: NB])*W +: W] = ch_sr[k*W +: W];
          tx_nn[(k ^ 1)*NB +: NB] = tx_nn[(k ^ 1)*NB +: NB] + 1'b1;
        end else pfull[k] = 1;
      end
    for (k = 0; k < K; k = k + 1) begin
      if (reg_we && reg_addr == A_CHAN + 2*k) cfgc_n[k*CHW +: CHW] = reg_wdata[CHW-1:0];
      // host push; a bridge's push into the same FIFO wins
      if (reg_we && reg_addr == A_CHAN + 2*k + 1 && !bridged[k] && tx_nn[k*NB +: NB] < D) begin
        tq_n[(k*D + tx_nn[k*NB +: NB])*W +: W] = reg_wdata[W-1:0];
        tx_nn[k*NB +: NB] = tx_nn[k*NB +: NB] + 1'b1;
      end
      // pop: the head was valid when read (rd_valid) and the FIFO held data
      // before this edge (an entry pushed at this edge is not the one read)
      if (reg_re && reg_addr == A_CHAN + 2*k + 1 && rd_valid && ch_rx_n[k*NB +: NB] != 0) begin
        rx_nn[k*NB +: NB] = rx_nn[k*NB +: NB] - 1'b1;
        rq_n[k*D*W +: D*W] = rq_n[k*D*W +: D*W] >> W;
      end
      ovr_n[k] = clr ? 1'b0 : (ch_ovr[k] | pfull[k]);
    end
    // faults and CTRL (halt uses the pre-write HALT_ON_FAULT)
    faults_n = clr ? 2'b00 : (faults | {pc_ev, ovf_ev});
    // SPEC 1.5 breakpoint: a firing row produces into a BP_PLACE place or is a BP_ROW row
    bp_hit = BRK && (((prod & bp_place) != 0) || ((fire & bp_row) != 0));
    run_n = ctrl_run && !(hof && (faults | {pc_ev, ovf_ev}) != 0) && !bp_hit;
    flag_n = BRK && !clr && (bp_flag || bp_hit);
    bpp_n = bp_place; bpr_n = bp_row;
    if (BRK)
      for (k = 0; k < 16; k = k + 1) begin
        if (k < MW && reg_we && reg_addr == A_BP_PLACE + k)
          for (j = 0; j < 16; j = j + 1) if (k*16 + j < P) bpp_n[k*16 + j] = reg_wdata[j];
        if (k < FW && reg_we && reg_addr == A_BP_ROW + k)
          for (j = 0; j < 16; j = j + 1) if (k*16 + j < R) bpr_n[k*16 + j] = reg_wdata[j];
      end
    // SPEC 1.5 FAULT_INFO: the first clock with OVERFLOW, PINCLASH or a FIFO
    // drop while valid is 0: {1, drop, clash, overflow, 0000, where}; held
    // until CLR_FAULT, which wins
    fi_sel = ovf_ev ? ovf_pl : pc_ev ? clash_pl : pfull;
    fi_cap = {1'b1, pfull != 0, pc_ev, ovf_ev, 4'b0, lowest(fi_sel)};
    fi_n = !FIC || clr ? 16'h0 : (!fault_info[15] && (ovf_ev || pc_ev || pfull != 0)) ? fi_cap
                                : fault_info;
    hof_n = hof; step_n = 0;
    if (wr_ctrl) begin
      run_n = reg_wdata[0]; hof_n = reg_wdata[2]; step_n = reg_wdata[1] && !reg_wdata[0];
    end
    // marking: M' = (M & ~consumed) | produced, then host MARK / TOKEN_SET / TOKEN_CLR
    m_w = (mark & ~cons) | prod;
    for (k = 0; k < MW; k = k + 1) begin
      if (reg_we && reg_addr == A_MARK + k && !run_en) m_w[k*16 +: 16] = reg_wdata;
      if (reg_we && reg_addr == A_TOKEN_SET + k) m_w[k*16 +: 16] = m_w[k*16 +: 16] | reg_wdata;
      if (reg_we && reg_addr == A_TOKEN_CLR + k) m_w[k*16 +: 16] = m_w[k*16 +: 16] & ~reg_wdata;
    end
    mark_n = m_w[P-1:0];
    // FIRED: sticky; a read clears the bits it returned, keeps bits fired at that edge
    fclr = 0;
    for (k = 0; k < FW; k = k + 1)
      if (reg_re && reg_addr == A_FIRED + k) fclr[k*16 +: 16] = rd_word;
    fired_n = (fired & ~fclr[R-1:0]) | fire;
    // row loading: ROW_SEL, ROW_DATA write (and read) advance (row, word)
    cfg_n = cfg_row; sel_n = row_sel; ptr_n = row_ptr;
    if (reg_we && reg_addr == A_ROW_SEL) begin sel_n = reg_wdata[SELB-1:0]; ptr_n = 0; end
    if ((reg_we || reg_re) && reg_addr == A_ROW_DATA) begin
      if (reg_we && row_sel < R) begin
        for (r = 0; r < R; r = r + 1) if (row_sel == r) begin
          roww = cfg_row[r*RB +: RB];
          for (k = 0; k < RW; k = k + 1) if (row_ptr == k) roww[k*16 +: 16] = reg_wdata;
          if (r >= T) roww[O_DELAY +: W_DELAY] = 0;      // immediate rows store no DELAY
          cfg_n[r*RB +: RB] = roww;
        end
      end
      if (row_ptr + 1 >= RW) begin ptr_n = 0; sel_n = row_sel + 1'b1; end
      else ptr_n = row_ptr + 1'b1;
    end
    // ages (SPEC 1.3.2): hold while the engine is idle
    age_n = age;
    if (run_en)
      for (r = 0; r < T; r = r + 1)
        if (!enabled[r] || age[r*DW +: DW] >= `FLD(r, DELAY)) age_n[r*DW +: DW] = 0;
        else age_n[r*DW +: DW] = age[r*DW +: DW] + 1'b1;
  end

  // ---------------------------------------- host reads (model.reg_read)
  // what a read at reg_addr returns, for all 128 addresses (0 if unused)
  reg [15:0] rd_ref;
  reg rdv_ref;                         // a FIFO read finds a byte
  reg strm_ref;                        // a stream port: ROW_DATA or a D_FIFO
  reg ok_ptr, ok_head, ok_open;        // per-channel conditions, one bit each
  integer h1, h2;
  always @* begin
    strm_ref = reg_addr == A_ROW_DATA;
    rd_ref = 0; rdv_ref = 0; ok_ptr = 1; ok_head = 1; ok_open = 1; h2 = 0;
    if (reg_addr == A_CTRL) rd_ref = {hof, 1'b0, ctrl_run};
    if (reg_addr == A_STATUS) begin
      rd_ref[3:0] = {bp_flag, ctrl_run, faults};
      for (h1 = 0; h1 < K; h1 = h1 + 1) begin
        rd_ref[4 + h1] = ch_ovr[h1];
        rd_ref[8 + h1] = ch_rx_n[h1*NB +: NB] != 0;
        rd_ref[12 + h1] = ch_tx_n[h1*NB +: NB] == D;
      end
    end
    for (h1 = 0; h1 < P; h1 = h1 + 1)
      if (reg_addr == A_MARK + h1 / 16) rd_ref[h1 % 16] = mark[h1];
    for (h1 = 0; h1 < R; h1 = h1 + 1)
      if (reg_addr == A_FIRED + h1 / 16) rd_ref[h1 % 16] = fired[h1];
    if (reg_addr == A_PIN_OUT) rd_ref = pin_out;
    if (reg_addr == A_PIN_OE) rd_ref = pin_oe;
    if (reg_addr == A_PIN_IN) rd_ref = pin_s;
    for (h1 = 0; h1 < NC; h1 = h1 + 1)
      if (reg_addr == A_COUNTER + h1) rd_ref = cnt_val[h1*CW +: CW];
    for (h1 = 0; h1 < K; h1 = h1 + 1) begin
      if (reg_addr == A_CHAN + 2*h1) begin
        rd_ref = ch_cfg[h1*CHW +: CHW];
        rd_ref[12:8] = {ch_ovr[h1], ch_rx_n[h1*NB +: NB] == D, ch_rx_n[h1*NB +: NB] == 0,
                        ch_tx_n[h1*NB +: NB] == D, ch_tx_n[h1*NB +: NB] == 0};
      end
      if (reg_addr == A_CHAN + 2*h1 + 1) begin
        rd_ref = rq[h1*D*W +: W];                      // oldest RX byte, 0 when empty
        strm_ref = 1;
        rdv_ref = ch_rx_n[h1*NB +: NB] != 0;
      end
      if (ch_tx_wp[h1*AB +: AB] != ((ch_tx_rp[h1*AB +: AB] + ch_tx_n[h1*NB +: NB]) & (D-1)) ||
          ch_rx_wp[h1*AB +: AB] != ((ch_rx_rp[h1*AB +: AB] + ch_rx_n[h1*NB +: NB]) & (D-1))) ok_ptr = 0;
      if (ch_tx_head[h1*W +: W] != tq[h1*D*W +: W] ||
          ch_rx_head[h1*W +: W] != rq[h1*D*W +: W]) ok_head = 0;
    end
    if (reg_addr == A_ROW_SEL) rd_ref = row_sel;
    if (reg_addr == A_ROW_DATA && RDBK)
      for (h1 = 0; h1 < R; h1 = h1 + 1)
        for (h2 = 0; h2 < RW; h2 = h2 + 1)
          if (row_sel == h1 && row_ptr == h2)
            rd_ref = cfg_row[h1*RB + h2*16 +: 16] & FMASK[h2*16 +: 16];
    if (FIC && reg_addr == A_FAULT_INFO) rd_ref = fault_info;
    if (BRK) begin
      for (h1 = 0; h1 < P; h1 = h1 + 1)
        if (reg_addr == A_BP_PLACE + h1 / 16) rd_ref[h1 % 16] = bp_place[h1];
      for (h1 = 0; h1 < R; h1 = h1 + 1)
        if (reg_addr == A_BP_ROW + h1 / 16) rd_ref[h1 % 16] = bp_row[h1];
    end
    case (reg_addr)                                    // ID and sizes (hw layout.ml)
      7'h7F: rd_ref = 16'h5043;
      7'h7E: rd_ref = RW;
      7'h7D: rd_ref = D;
      7'h7C: rd_ref = P;
      7'h7B: rd_ref = R;
      7'h7A: rd_ref = T;
      7'h79: rd_ref = NC * 256 + K;
      default: ;
    endcase
    // an open read that found a FIFO byte: that byte is still the head
    if (spi_dp && spi_rw && !rd_load && rd_valid && !(rdv_ref && rd_word == rd_ref)) ok_open = 0;
    if (rd_load && spi_bit != 0) ok_open = 0;          // a word is latched before its first bit
  end

  // --------------------------------------------------------- the checks
  reg f_past = 0;                    // one clock since the start
  reg f_go = 0;                      // previous clock was out of reset
  reg [1:0] f_sync = 0;              // clocks since reset, up to 3, for the synchroniser
  reg [15:0] d1, d2, d3;
  reg [P-1:0] e_mark; reg [R-1:0] e_fired; reg [1:0] e_faults;
  reg e_run, e_hof, e_step;
  reg [15:0] e_po, e_poe;
  reg [NC*CW-1:0] e_cnt, e_rld;
  reg [K*W-1:0] e_sr; reg [K*CHW-1:0] e_cfgc;
  reg [P-1:0] e_bpp; reg [R-1:0] e_bpr; reg e_flag; reg [15:0] e_fi; reg [K*NB-1:0] e_tx, e_rx; reg [K-1:0] e_ovr;
  reg [R*RB-1:0] e_cfg; reg [SELB-1:0] e_sel; reg [RPB-1:0] e_ptr;
  reg [T*DW-1:0] e_age;
  reg [K*D*W-1:0] e_tq, e_rq; reg [15:0] e_rdw; reg e_rdv;
  // (DELAY+1)th-enabled-clock observer, per timed row, independent of age
  reg [T*(DW+1)-1:0] obs;
  reg [T-1:0] obs_ok = 0;
  reg [T*DW-1:0] dly_prev;
  reg [T-1:0] obs_valid;
  integer i1, i2, i3, i5;
  always @* for (i1 = 0; i1 < T; i1 = i1 + 1)
    obs_valid[i1] = obs_ok[i1] && `FLD(i1, DELAY) == dly_prev[i1*DW +: DW];

  always @(posedge clk) begin
    f_past <= 1;
    f_go <= rst_n;
    f_up <= !rst_n ? 2'd0 : (f_up == 2'd2 ? 2'd2 : f_up + 1'b1);
    f_sync <= !rst_n ? 2'd0 : (f_sync == 2'd3 ? 2'd3 : f_sync + 1'b1);
    d1 <= pins_in; d2 <= d1; d3 <= d2;
    e_mark <= mark_n; e_fired <= fired_n; e_faults <= faults_n;
    e_run <= run_n; e_hof <= hof_n; e_step <= step_n;
    e_po <= po_n; e_poe <= poe_n; e_cnt <= cnt_n; e_rld <= rld_n;
    e_sr <= sr_n; e_cfgc <= cfgc_n; e_tx <= tx_nn; e_rx <= rx_nn; e_ovr <= ovr_n;
    e_cfg <= cfg_n; e_sel <= sel_n; e_ptr <= ptr_n; e_age <= age_n;
    e_bpp <= bpp_n; e_bpr <= bpr_n; e_flag <= flag_n; e_fi <= fi_n;
    e_tq <= tq_n; e_rq <= rq_n;
    e_rdw <= rd_load ? rd_ref : rd_word; e_rdv <= rd_load ? rdv_ref : rd_valid;
    dly_prev <= 0;
    for (i2 = 0; i2 < T; i2 = i2 + 1) begin
      dly_prev[i2*DW +: DW] <= `FLD(i2, DELAY);
      if (!rst_n) obs_ok[i2] <= 0;
      else if (run_en && (!enabled[i2] || ready[i2])) begin
        obs[i2*(DW+1) +: DW+1] <= 0; obs_ok[i2] <= 1;
      end else begin
        if (run_en) obs[i2*(DW+1) +: DW+1] <= obs[i2*(DW+1) +: DW+1] + 1'b1;
        obs_ok[i2] <= obs_valid[i2];
      end
    end
  end

  // Initial-state hygiene for BMC from a free state (k-induction ignores it:
  // these are also asserted below, every clock).
  reg init_ok;
  always @* begin
    init_ok = 1;
`ifdef PETRI_HOST
    if (!ok_ptr || !ok_open) init_ok = 0;              // asserted: p_fifo_ptr, p_rx_open
`endif
    for (i5 = 0; i5 < K; i5 = i5 + 1)
      if (ch_tx_n[i5*NB +: NB] > D || ch_rx_n[i5*NB +: NB] > D) init_ok = 0;
    for (i5 = T; i5 < R; i5 = i5 + 1)
      if (cfg_row[i5*RB + O_DELAY +: W_DELAY] != 0) init_ok = 0;
    if (reg_we && reg_re) init_ok = 0;
    if (row_ptr >= RW) init_ok = 0;
    // start-high option: the start may be any clock, in or out of reset; only
    // the design's two start-up flops must agree with f_up (asserted: p_start)
    if (SHI && (f_up == 2'd3 || start_up != (!rst_n ? 2'b00 : {f_up == 2'd2, f_up != 2'd0}))) init_ok = 0;
    if (SHI && f_up == 0 && reg_we) init_ok = 0;         // asserted: p_start_quiet
    if (!f_past) assume (init_ok);
  end
`ifdef PETRI_LATCH_CFG
  // Latch config (hw/src/regs.ml, cfg_latch.ml). A ROW_DATA write is captured
  // (cfg_wdata, cfg_trow, cfg_tword) at its edge; cfg_arm, then cfg_pulse one
  // clock later opens the target word's latches for one clock. The design
  // relies on ROW_DATA writes being at least 16 SPI clocks apart (one SPI
  // word), so D is stable around the pulse: assumed here as "no ROW_DATA
  // write while a write is armed or pulsing", and proved of the SPI decoder
  // for every host (32 clocks: p_wr_space in spi_props.sv, formal/unit.sh). The latches are modelled at
  // clock granularity (yosys async2sync: Q = G ? D : held), exact when G and
  // D settle within a clock. The flop-driven G and that spacing give this on
  // every clock but one: a reset that falls while a pulse is open clears G and
  // D inside the clock (notes/FORMAL.md, "Not covered").
  always @* assume (!(reg_we && reg_addr == A_ROW_DATA && (cfg_arm || cfg_pulse)));
  reg [R*RB-1:0] l_hold, l_exp;        // config one clock ago; expected config now
  reg [15:0] l_wd; reg [7:0] l_tr; reg [RPB-1:0] l_tw; reg l_arm, l_pulse;
  reg [RB-1:0] l_row;
  integer i6, i7;
  always @(posedge clk) begin
    l_hold <= cfg_row;
    l_wd <= (reg_we && reg_addr == A_ROW_DATA) ? reg_wdata : cfg_wdata;
    l_tr <= (reg_we && reg_addr == A_ROW_DATA) ? row_sel : cfg_trow;
    l_tw <= (reg_we && reg_addr == A_ROW_DATA) ? row_ptr : cfg_tword;
    l_arm <= reg_we && reg_addr == A_ROW_DATA;
    l_pulse <= cfg_arm;
  end
  always @* begin
    l_exp = l_hold; l_row = 0;
    if (cfg_pulse)                     // transparent this clock: the captured word lands
      for (i6 = 0; i6 < R; i6 = i6 + 1) if (cfg_trow == i6) begin
        l_row = l_hold[i6*RB +: RB];
        for (i7 = 0; i7 < RW; i7 = i7 + 1) if (cfg_tword == i7) l_row[i7*16 +: 16] = cfg_wdata;
        if (i6 >= T) l_row[O_DELAY +: W_DELAY] = 0;      // immediate rows store no DELAY
        l_exp[i6*RB +: RB] = l_row;
      end
  end
`endif
`ifdef PETRI_CFG_FROZEN
  // Optional: the configuration is held after load (no ROW_DATA writes).
  always @* assume (!(reg_we && reg_addr == A_ROW_DATA));
`endif

  // per-row / per-channel conditions folded into one bit each (one label each)
  reg ok_fifo, ok_imm, ok_timing, ok_obs;
  always @* begin
    ok_fifo = 1; ok_imm = 1; ok_timing = 1; ok_obs = 1;
    for (i3 = 0; i3 < K; i3 = i3 + 1)
      if (ch_tx_n[i3*NB +: NB] > D || ch_rx_n[i3*NB +: NB] > D) ok_fifo = 0;
    for (i3 = T; i3 < R; i3 = i3 + 1)
      if (cfg_row[i3*RB + O_DELAY +: W_DELAY] != 0) ok_imm = 0;
    for (i3 = 0; i3 < T; i3 = i3 + 1) if (obs_valid[i3]) begin
      if (run_en && ready[i3] != (enabled[i3] && obs[i3*(DW+1) +: DW+1] == `FLD(i3, DELAY)))
        ok_timing = 0;
      if (obs[i3*(DW+1) +: DW+1] != age[i3*DW +: DW] ||
          obs[i3*(DW+1) +: DW+1] > `FLD(i3, DELAY)) ok_obs = 0;
    end
  end

  always @(posedge clk) begin
    // ---- every clock (combinational relations)
    p_bus_onehot: assert (!(reg_we && reg_re));
    p_ptr_bound: assert (row_ptr < RW);
    p_engine: assert (run_en == (ctrl_run || step_pending));
    // start-high option: the pads also show ui_in[7] in reset and for the
    // first two clocks out of it
    p_pin_port: assert (pins_out == (pin_out | ((SHI && !(rst_n && f_up == 2'd2)) ?
                                     {1'b0, {7{pins_in[15]}}, 8'h00} : 16'h0)) && pins_oe == pin_oe);
`ifdef PETRI_START_CTRL
    // control, must FAIL: a run can start with the engine already going and a
    // host write landing, long after reset
    if (!f_past) p_start_ctrl: assert (!(rst_n && f_up == 2'd2 && run_en && reg_we));
`endif
    if (SHI) p_start: assert (start_up == (!rst_n ? 2'b00 : {f_up == 2'd2, f_up != 2'd0}));
    if (SHI && f_up == 0) p_start_quiet: assert (!reg_we);   // no host write that early
    p_fifo_bound: assert (ok_fifo);
    p_imm_nodelay: assert (ok_imm);
`ifdef PETRI_HOST
    p_fifo_ptr: assert (ok_ptr);           // write pointer = read pointer + count
    p_fifo_head: assert (ok_head);         // the head LOAD and the host see is the oldest entry
    // the decoder proved in spi_props.sv sits on the core's SPI pins, and the
    // stream ports are exactly ROW_DATA and the FIFOs
    p_spi_wires: assert (spi_core == spi_port);
    p_stream: assert (spi_no_inc == strm_ref);
    // host reads: the multiplexer shows the addressed register, every address
    p_rd_data: assert (rd_data == rd_ref);
    // while a FIFO read is being clocked out, its byte stays the head, so the
    // byte popped at the end is the byte the host got (none lost or doubled)
    p_rx_open: assert (ok_open);
    if (reg_re && rd_valid) p_rx_read: assert (rd_word == rd_ref && rdv_ref);
`endif
    if (rst_n) begin
      if (run_en) begin
        p_enabled: assert (enabled == en_ref);
        p_ready: assert (ready == rdy_ref);
      end
      // maximal step under lower-index-wins; no blocked or idle-clock firing
      p_fire: assert (fire == fire_ref);
      // a timed row fires exactly on its (DELAY+1)th consecutive enabled clock
      p_timing: assert (ok_timing);
      p_obs_age: assert (ok_obs);           // lemma: observer = age <= DELAY
    end
    // ---- next-state relations (previous clock and this clock out of reset:
    // state flops reset asynchronously from the synchronised reset, so a
    // clock in reset shows reset values at once; p_areset checks those)
    if (f_past && f_go && rst_n) begin
      p_mark: assert (mark == e_mark);
      p_age: assert (age == e_age);
      p_flt: assert (faults == e_faults);
      p_ctrl: assert (ctrl_run == e_run && hof == e_hof && step_pending == e_step);
      p_pins: assert (pin_out == e_po && pin_oe == e_poe);
      p_cnt: assert (cnt_val == e_cnt);
      p_rld: assert (cnt_rld == e_rld);
      p_ch_sr: assert (ch_sr == e_sr);
      p_ch_cfg: assert (ch_cfg == e_cfgc);
      p_ch_fifo: assert (ch_tx_n == e_tx && ch_rx_n == e_rx);
      p_ch_ovr: assert (ch_ovr == e_ovr);
`ifdef PETRI_HOST
      // FIFO order: pop removes the oldest entry, a push appends the right byte
      // (host data, own or bridged shift register), nothing else changes
      p_tx_data: assert (tq == e_tq);
      p_rx_data: assert (rq == e_rq);
      p_rd_latch: assert (rd_word == e_rdw && rd_valid == e_rdv);   // latched at rd_load, then held
`endif
      p_fired: assert (fired == e_fired);
`ifndef PETRI_LATCH_CFG
      p_row_land: assert ((cfg_row & {R{FMASK}}) == (e_cfg & {R{FMASK}}));   // write lands; nothing else changes (field bits)
`else
      // latch config: the capture pipeline, then the word lands on the pulse clock
      p_cfg_pipe: assert (cfg_wdata == l_wd && cfg_trow == l_tr && cfg_tword == l_tw
                          && cfg_arm == l_arm && cfg_pulse == l_pulse);
`endif
      p_row_ptr: assert (row_sel == e_sel && row_ptr == e_ptr);
      p_bp: assert (bp_place == e_bpp && bp_row == e_bpr && bp_flag == e_flag);   // SPEC 1.5
      p_finfo: assert (fault_info == e_fi);                                        // SPEC 1.5
    end
`ifdef PETRI_LATCH_CFG
    // latch config has no reset: the word lands (or holds) every clock
    if (f_past) p_row_land: assert ((cfg_row & {R{FMASK}}) == (l_exp & {R{FMASK}}));
`endif
    // ---- in reset (async assert from the synchronised reset): reset values now
`ifndef PETRI_SYNC_RESET    // the self-test core keeps a synchronous clear
    if (!rst_n) begin
      p_areset: assert (!ctrl_run && !step_pending && !hof && mark == 0 && faults == 0
                        && age == 0 && cnt_val == 0 && cnt_rld == 0 && fired == 0
                        && pin_out == 0 && pin_oe == 0 && pin_s == 0 && pin_p == 0
                        && ch_tx_n == 0 && ch_rx_n == 0 && ch_ovr == 0
                        && row_sel == 0 && row_ptr == 0
                        && bp_place == 0 && bp_row == 0 && !bp_flag && fault_info == 0
                        && ch_sr == 0 && ch_cfg == 0 && !cfg_arm && !cfg_pulse
                        && cfg_wdata == 0 && cfg_trow == 0 && cfg_tword == 0
                        && rd_word == 0 && !rd_valid);
      p_sync_rst: assert (pin_m == 0);     // the synchroniser's first flop
      // a clock in reset leaves every stored row alone
`ifdef PETRI_LATCH_CFG
      // Not claimed for the one clock in which a config pulse was due (armed
      // before a reset that has just fallen): the reset clears the latch gate
      // and its data together inside that clock, which one value per clock
      // cannot show. notes/FORMAL.md, "Not covered".
      if (f_past && !(f_go && l_pulse))
        p_rst_rows: assert ((cfg_row & {R{FMASK}}) == (l_hold & {R{FMASK}}));
`else
      if (f_past) p_rst_rows: assert ((cfg_row & {R{FMASK}}) == (e_cfg & {R{FMASK}}));
`endif
    end
`endif
    // ---- after a clock in reset: model.reset() state
    if (f_past && !f_go) begin
      p_reset: assert (!ctrl_run && !step_pending && !hof && mark == 0 && faults == 0
                       && age == 0 && cnt_val == 0 && cnt_rld == 0 && fired == 0
                       && pin_out == 0 && pin_oe == 0 && ch_tx_n == 0 && ch_rx_n == 0
                       && ch_ovr == 0 && row_sel == 0 && row_ptr == 0);
    end
    // ---- two-flop synchroniser: pin_s is pins_in two clocks ago, pin_p three
    if (f_sync == 2'd3 && rst_n) p_sync: assert (pin_s == d2 && pin_p == d3);
  end
endmodule
`undef FLD
