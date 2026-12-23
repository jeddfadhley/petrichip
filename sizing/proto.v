// PetriChip sizing prototype (lane G, 23 Dec 2026). NOT the real RTL.
//
// Plain Verilog, parameterised, structurally faithful to SPEC.md section 1:
// row config in storage cells written as 16-bit words (ROW_SEL/ROW_DATA),
// all-to-all IN/OUT mask matrix against the marking, two test/inhibitor arcs,
// two pin guards, counter and data guards, timed rows with a 16-bit age,
// lowest-index-wins conflict (one prefix-OR per place), maximal step,
// pin/counter/channel actions with priority, FIFOs, sticky FIRED and faults,
// a small SPI host. Function is approximate; it exists so that synthesis
// and placement see the right amount and shape of logic and wiring.
//
// Same ports as petrichip_core, so it drops into src/tt_um_petrichip.v.
//
// LATCH=1 stores row config in latches (dlhq) instead of flops (the SPEC
// fallback "latch-based config"); the latch enable here is a decoded,
// registered strobe (sizing only, not the glitch-safe scheme).

`default_nettype none

module petrichip_core #(
    parameter P = 32,    // places
    parameter R = 48,    // transition rows
    parameter T = 32,    // timed rows (rows 0..T-1), 16-bit DELAY and age
    parameter C = 4,     // 8-bit counters
    parameter K = 2,     // data channels
    parameter D = 8,     // FIFO depth (TX and RX each)
    parameter LATCH = 0, // 1: config in latches
    parameter PA_OR = 0  // 1: OR-combine pin actions (no priority mux)
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        spi_sck,
    input  wire        spi_cs_n,
    input  wire        spi_mosi,
    output wire        spi_miso,
    input  wire [15:0] pins_in,
    output wire [15:0] pins_out,
    output wire [15:0] pins_oe
);
  function integer clog2;
    input integer v;
    integer i;
    begin
      clog2 = 0;
      for (i = v - 1; i > 0; i = i >> 1) clog2 = clog2 + 1;
      if (clog2 == 0) clog2 = 1;
    end
  endfunction

  localparam LP = clog2(P);
  localparam LC = clog2(C);
  localparam LK = clog2(K);
  localparam LD = clog2(D);
  localparam LR = clog2(R);
  // row field layout
  localparam O_IN  = 0;
  localparam O_OUT = O_IN + P;
  localparam WT    = LP + 2;            // test arc: idx, valid, polarity
  localparam O_T0  = O_OUT + P;
  localparam O_T1  = O_T0 + WT;
  localparam O_PG0 = O_T1 + WT;         // pin guard: pin[4], mode[3]
  localparam O_PG1 = O_PG0 + 7;
  localparam O_CG  = O_PG1 + 7;         // counter guard: ctr, mode[2]
  localparam O_DG  = O_CG + LC + 2;     // data guard: chan, mode[2]
  localparam O_PA0 = O_DG + LK + 2;     // pin action: pin[4], mode[3]
  localparam O_PA1 = O_PA0 + 7;
  localparam O_CA  = O_PA1 + 7;         // counter action: ctr, mode[2]
  localparam O_DA  = O_CA + LC + 2;     // data action: chan, mode[2]
  localparam NB0   = O_DA + LK + 2;     // untimed row bits
  localparam NBT   = NB0 + 16;          // timed row bits (DELAY)
  localparam NW    = (NBT + 15) / 16;   // words per row
  localparam LW    = clog2(NW);

  // ------------------------------------------------------------------
  // Host SPI (mode 0, sampled with clk; command byte then 16-bit words)
  // ------------------------------------------------------------------
  reg [2:0] sck_s, cs_s, mosi_s;
  always @(posedge clk) begin
    sck_s  <= {sck_s[1:0], spi_sck};
    cs_s   <= {cs_s[1:0], spi_cs_n};
    mosi_s <= {mosi_s[1:0], spi_mosi};
  end
  wire sck_rise = sck_s[1] & ~sck_s[2];
  wire sck_fall = ~sck_s[1] & sck_s[2];
  wire cs_act   = ~cs_s[1];

  reg  [4:0]  bitcnt;
  reg  [15:0] sh_in, sh_out;
  reg         have_cmd, rnw;
  reg  [6:0]  addr;
  reg         h_we;
  reg  [6:0]  h_waddr;
  reg  [15:0] h_wdata;
  reg         h_re;          // read strobe (FIFO pop side effects)
  wire [15:0] rdata;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      bitcnt <= 0; have_cmd <= 0; rnw <= 0; addr <= 0; h_we <= 0; h_re <= 0;
      sh_in <= 0; sh_out <= 0; h_waddr <= 0; h_wdata <= 0;
    end else begin
      h_we <= 0; h_re <= 0;
      if (!cs_act) begin
        bitcnt <= 0; have_cmd <= 0;
      end else if (sck_rise) begin
        sh_in <= {sh_in[14:0], mosi_s[1]};
        if (!have_cmd && bitcnt == 7) begin
          have_cmd <= 1; bitcnt <= 0;
          rnw <= sh_in[6]; addr <= {sh_in[5:0], mosi_s[1]};
        end else if (have_cmd && bitcnt == 15) begin
          bitcnt <= 0;
          if (!rnw) begin h_we <= 1; h_waddr <= addr; h_wdata <= {sh_in[14:0], mosi_s[1]}; end
          else h_re <= 1;
          addr <= addr + 1'b1;
        end else bitcnt <= bitcnt + 1'b1;
      end else if (sck_fall) begin
        if (have_cmd && bitcnt == 0) sh_out <= rdata;
        else sh_out <= {sh_out[14:0], 1'b0};
      end
    end
  end
  assign spi_miso = sh_out[15];

  // control registers
  reg        run, step, halt_on_fault;
  reg [LR-1:0] row_sel;
  reg [LW-1:0] word_ptr;
  reg        cfg_we;   // registered config write strobe
  reg [15:0] cfg_wd;
  reg [LR-1:0] cfg_row;
  reg [LW-1:0] cfg_word;
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      run <= 0; step <= 0; halt_on_fault <= 0; row_sel <= 0; word_ptr <= 0;
      cfg_we <= 0; cfg_wd <= 0; cfg_row <= 0; cfg_word <= 0;
    end else begin
      step <= 0; cfg_we <= 0;
      if (h_we && h_waddr == 7'h01) begin
        run <= h_wdata[0]; step <= h_wdata[1]; halt_on_fault <= h_wdata[2];
      end
      if (h_we && h_waddr == 7'h18) begin row_sel <= h_wdata[LR-1:0]; word_ptr <= 0; end
      if (h_we && h_waddr == 7'h19) begin
        cfg_we <= 1; cfg_wd <= h_wdata; cfg_row <= row_sel; cfg_word <= word_ptr;
        if (word_ptr == NW - 1) begin word_ptr <= 0; row_sel <= row_sel + 1'b1; end
        else word_ptr <= word_ptr + 1'b1;
      end
    end
  end
  wire tick = run | step;

  // ------------------------------------------------------------------
  // Pins: two-flop synchroniser plus previous sample for edges
  // ------------------------------------------------------------------
  reg [15:0] pin_s1, pin_s2, pin_s3;
  always @(posedge clk) begin
    pin_s1 <= pins_in; pin_s2 <= pin_s1; pin_s3 <= pin_s2;
  end

  // ------------------------------------------------------------------
  // State: marking, counters, channels
  // ------------------------------------------------------------------
  reg  [P-1:0] mark;
  reg  [7:0]   cnt    [0:C-1];
  reg  [7:0]   reload [0:C-1];
  reg  [7:0]   dsh    [0:K-1];
  reg  [3:0]   din_pin[0:K-1];
  reg  [7:0]   txf    [0:K*D-1];
  reg  [7:0]   rxf    [0:K*D-1];
  reg  [LD:0]  tx_n   [0:K-1];
  reg  [LD-1:0] tx_rd [0:K-1];
  reg  [LD-1:0] tx_wr [0:K-1];
  reg  [LD:0]  rx_n   [0:K-1];
  reg  [LD-1:0] rx_rd [0:K-1];
  reg  [LD-1:0] rx_wr [0:K-1];
  reg  [K-1:0] rx_ovf;
  reg  [15:0]  pout, poe;
  reg          f_overflow, f_pinclash;

  wire [C-1:0] cnt_zero;
  wire [K-1:0] tx_empty, dbit;
  genvar gi;
  generate
    for (gi = 0; gi < C; gi = gi + 1) begin : g_cz
      assign cnt_zero[gi] = (cnt[gi] == 0);
    end
    for (gi = 0; gi < K; gi = gi + 1) begin : g_ch
      assign tx_empty[gi] = (tx_n[gi] == 0);
      assign dbit[gi]     = dsh[gi][7];
    end
  endgenerate

  // pin guard: mode 0 none, 1 high, 2 low, 3 rise, 4 fall
  function pg_ok;
    input [6:0] g;
    input [15:0] s, sp;
    reg cur, prv;
    begin
      cur = s[g[3:0]]; prv = sp[g[3:0]];
      case (g[6:4])
        3'd0: pg_ok = 1'b1;
        3'd1: pg_ok = cur;
        3'd2: pg_ok = ~cur;
        3'd3: pg_ok = cur & ~prv;
        3'd4: pg_ok = ~cur & prv;
        default: pg_ok = 1'b1;
      endcase
    end
  endfunction

  // ------------------------------------------------------------------
  // Rows
  // ------------------------------------------------------------------
  wire [R*P-1:0] in_m, out_m;
  wire [R*7-1:0] pa0, pa1;
  wire [R*(LC+2)-1:0] ca;
  wire [R*(LK+2)-1:0] da;
  wire [R-1:0] ready;

  genvar r;
  generate
    for (r = 0; r < R; r = r + 1) begin : g_row
      localparam NB = (r < T) ? NBT : NB0;
      wire [NW*16-1:0] c;
      genvar w;
      for (w = 0; w < NW; w = w + 1) begin : g_w
        localparam LO = w * 16;
        localparam WB = (LO >= NB) ? 0 : ((NB - LO) > 16 ? 16 : (NB - LO));
        if (WB == 0) begin : g_none
          assign c[LO +: 16] = 16'h0;
        end else begin : g_store
          reg [WB-1:0] q;
          if (LATCH) begin : g_lat
            // registered strobe as latch enable (sizing only)
            reg en;
            always @(posedge clk) en <= cfg_we && cfg_row == r && cfg_word == w;
            always @* if (en) q = cfg_wd[WB-1:0];
          end else begin : g_ff
            always @(posedge clk)
              if (cfg_we && cfg_row == r && cfg_word == w) q <= cfg_wd[WB-1:0];
          end
          if (WB < 16) begin : g_pad
            assign c[LO +: 16] = {{(16 - WB){1'b0}}, q};
          end else begin : g_full
            assign c[LO +: 16] = q;
          end
        end
      end

      wire [P-1:0] inm  = c[O_IN +: P];
      wire [P-1:0] outm = c[O_OUT +: P];
      wire [WT-1:0] t0 = c[O_T0 +: WT], t1 = c[O_T1 +: WT];
      wire [6:0] pg0 = c[O_PG0 +: 7], pg1 = c[O_PG1 +: 7];
      wire [LC+1:0] cg = c[O_CG +: LC + 2];
      wire [LK+1:0] dg = c[O_DG +: LK + 2];
      wire [LK+1:0] dax = c[O_DA +: LK + 2];

      // test / inhibitor arcs: {pol, valid, idx}
      wire t0_ok = ~t0[LP] | (mark[t0[LP-1:0]] ^ t0[LP+1]);
      wire t1_ok = ~t1[LP] | (mark[t1[LP-1:0]] ^ t1[LP+1]);
      // pin guards: mode 0 none, 1 high, 2 low, 3 rise, 4 fall
      wire g0_ok = pg_ok(pg0, pin_s2, pin_s3);
      wire g1_ok = pg_ok(pg1, pin_s2, pin_s3);
      wire cz = cnt_zero[cg[LC-1:0]];
      wire cg_ok = (cg[LC+1:LC] == 2'd0) | (cg[LC+1:LC] == 2'd1 & cz) | (cg[LC+1:LC] == 2'd2 & ~cz);
      wire db = dbit[dg[LK-1:0]], te = tx_empty[dg[LK-1:0]];
      wire dg_ok = (dg[LK+1:LK] == 2'd0) | (dg[LK+1:LK] == 2'd1 & db) |
                   (dg[LK+1:LK] == 2'd2 & ~db) | (dg[LK+1:LK] == 2'd3 & te);
      // LOAD (mode 1) needs data in the TX FIFO
      wire ld_ok = ~(dax[LK+1:LK] == 2'd1) | ~tx_empty[dax[LK-1:0]];
      wire en = &(~inm | mark) & t0_ok & t1_ok & g0_ok & g1_ok & cg_ok & dg_ok & ld_ok;

      if (r < T) begin : g_timed
        wire [15:0] dly = c[NB0 +: 16];
        reg  [15:0] age;
        wire rdy = en & (age == dly);
        always @(posedge clk or negedge rst_n)
          if (!rst_n) age <= 0;
          else if (tick) age <= (en & ~rdy) ? age + 1'b1 : 16'd0;
        assign ready[r] = rdy & tick;
      end else begin : g_imm
        assign ready[r] = en & tick;
      end

      assign in_m[r*P +: P]  = inm;
      assign out_m[r*P +: P] = outm;
      assign pa0[r*7 +: 7] = c[O_PA0 +: 7];
      assign pa1[r*7 +: 7] = c[O_PA1 +: 7];
      assign ca[r*(LC+2) +: LC+2] = c[O_CA +: LC + 2];
      assign da[r*(LK+2) +: LK+2] = dax;
    end
  endgenerate

  // ------------------------------------------------------------------
  // Conflict: prefix-OR of claimed places, lower index wins
  // ------------------------------------------------------------------
  wire [P-1:0] claim [0:R];
  wire [R-1:0] fire;
  assign claim[0] = {P{1'b0}};
  generate
    for (r = 0; r < R; r = r + 1) begin : g_cf
      wire [P-1:0] im = in_m[r*P +: P];
      assign fire[r]     = ready[r] & ~|(im & claim[r]);
      assign claim[r+1]  = claim[r] | (im & {P{ready[r]}});
    end
  endgenerate

  // consumed / produced: OR over rows
  reg [P-1:0] consumed, produced;
  reg         ovf_now;
  integer i, j;
  always @* begin
    consumed = 0; produced = 0; ovf_now = 0;
    for (i = 0; i < R; i = i + 1) begin
      consumed = consumed | (in_m[i*P +: P] & {P{fire[i]}});
      ovf_now  = ovf_now | |(produced & out_m[i*P +: P] & {P{fire[i]}});
      produced = produced | (out_m[i*P +: P] & {P{fire[i]}});
    end
    ovf_now = ovf_now | |(produced & mark & ~consumed);
  end

  // ------------------------------------------------------------------
  // Pin actions: per pin, lowest firing row wins; clash if two act
  // mode 0 none, 1 HIGH, 2 LOW, 3 TOGGLE, 4 DATA, 5 RELEASE, 6 OD_DATA
  // ------------------------------------------------------------------
  reg [2:0]  pmode [0:15];
  reg        pdat  [0:15];
  reg [15:0] pact, pclash;
  reg        sel0, sel1;
  integer pp;
  always @* begin
    pact = 0; pclash = 0;
    for (pp = 0; pp < 16; pp = pp + 1) begin pmode[pp] = 0; pdat[pp] = 0; end
    if (PA_OR) begin
      // OR-combine: no priority mux; two actions on one pin are PINCLASH
      // and the pin result is then the OR of the modes (needs a SPEC change)
      for (i = 0; i < R; i = i + 1)
        for (pp = 0; pp < 16; pp = pp + 1) begin
          sel0 = fire[i] && pa0[i*7 +: 4] == pp && pa0[i*7+4 +: 3] != 0;
          sel1 = fire[i] && pa1[i*7 +: 4] == pp && pa1[i*7+4 +: 3] != 0;
          pclash[pp] = pclash[pp] | (pact[pp] & (sel0 | sel1)) | (sel0 & sel1);
          pact[pp] = pact[pp] | sel0 | sel1;
          pmode[pp] = pmode[pp] | ({3{sel0}} & pa0[i*7+4 +: 3]) | ({3{sel1}} & pa1[i*7+4 +: 3]);
          pdat[pp] = pdat[pp] | ((sel0 | sel1) & dbit[da[i*(LK+2) +: LK]]);
        end
    end else
    for (i = R - 1; i >= 0; i = i - 1)
      for (pp = 0; pp < 16; pp = pp + 1) begin
        if (fire[i] && pa1[i*7 +: 4] == pp && pa1[i*7+4 +: 3] != 0) begin
          pclash[pp] = pclash[pp] | pact[pp]; pact[pp] = 1;
          pmode[pp] = pa1[i*7+4 +: 3]; pdat[pp] = dbit[da[i*(LK+2) +: LK]];
        end
        if (fire[i] && pa0[i*7 +: 4] == pp && pa0[i*7+4 +: 3] != 0) begin
          pclash[pp] = pclash[pp] | pact[pp]; pact[pp] = 1;
          pmode[pp] = pa0[i*7+4 +: 3]; pdat[pp] = dbit[da[i*(LK+2) +: LK]];
        end
      end
  end

  // counter actions: mode 1 RELOAD, 2 DEC
  reg [1:0] cact [0:C-1];
  integer cc;
  always @* begin
    for (cc = 0; cc < C; cc = cc + 1) cact[cc] = 0;
    for (i = R - 1; i >= 0; i = i - 1)
      for (cc = 0; cc < C; cc = cc + 1)
        if (fire[i] && ca[i*(LC+2) +: LC] == cc && ca[i*(LC+2)+LC +: 2] != 0)
          cact[cc] = ca[i*(LC+2)+LC +: 2];
  end

  // channel actions: mode 1 LOAD, 2 SHIFT, 3 PUSH
  reg [1:0] dact [0:K-1];
  integer kk;
  always @* begin
    for (kk = 0; kk < K; kk = kk + 1) dact[kk] = 0;
    for (i = R - 1; i >= 0; i = i - 1)
      for (kk = 0; kk < K; kk = kk + 1)
        if (fire[i] && da[i*(LK+2) +: LK] == kk && da[i*(LK+2)+LK +: 2] != 0)
          dact[kk] = da[i*(LK+2)+LK +: 2];
  end

  // ------------------------------------------------------------------
  // Sequential update
  // ------------------------------------------------------------------
  reg [R-1:0] fired_sticky;
  integer spp, scc, skk, sj;
  wire halted = halt_on_fault & (f_overflow | f_pinclash);
  always @(posedge clk or negedge rst_n) begin
    if (!rst_n) begin
      mark <= 0; pout <= 0; poe <= 0; f_overflow <= 0; f_pinclash <= 0;
      fired_sticky <= 0; rx_ovf <= 0;
      for (scc = 0; scc < C; scc = scc + 1) begin cnt[scc] <= 0; reload[scc] <= 0; end
      for (skk = 0; skk < K; skk = skk + 1) begin
        dsh[skk] <= 0; din_pin[skk] <= 0; tx_n[skk] <= 0; tx_rd[skk] <= 0; tx_wr[skk] <= 0;
        rx_n[skk] <= 0; rx_rd[skk] <= 0; rx_wr[skk] <= 0;
      end
    end else begin
      // host writes
      if (h_we && h_waddr[6:3] == 4'h0 && h_waddr[2:0] >= 3) begin
        for (sj = 0; sj < P; sj = sj + 1)
          if (sj / 16 == h_waddr[1:0]) begin
            if (h_waddr[2] == 0) mark[sj] <= mark[sj] | h_wdata[sj % 16];   // TOKEN_SET
            else                 mark[sj] <= mark[sj] & ~h_wdata[sj % 16];  // TOKEN_CLR
          end
      end
      if (h_we && h_waddr[6:2] == 5'b00011) reload[h_waddr[LC-1:0]] <= h_wdata[7:0];
      if (h_we && h_waddr == 7'h1A) fired_sticky <= 0;
      if (h_we && h_waddr == 7'h02) begin f_overflow <= 0; f_pinclash <= 0; end

      if (tick && !halted) begin
        mark <= (mark & ~consumed) | produced;
        fired_sticky <= fired_sticky | fire;
        if (ovf_now) f_overflow <= 1;
        if (|pclash) f_pinclash <= 1;
        for (spp = 0; spp < 16; spp = spp + 1)
          case (pmode[spp])
            3'd1: begin pout[spp] <= 1; poe[spp] <= 1; end
            3'd2: begin pout[spp] <= 0; poe[spp] <= 1; end
            3'd3: begin pout[spp] <= ~pout[spp]; poe[spp] <= 1; end
            3'd4: begin pout[spp] <= pdat[spp]; poe[spp] <= 1; end
            3'd5: poe[spp] <= 0;
            3'd6: begin pout[spp] <= 0; poe[spp] <= ~pdat[spp]; end
            default: ;
          endcase
        for (scc = 0; scc < C; scc = scc + 1)
          case (cact[scc])
            2'd1: cnt[scc] <= reload[scc];
            2'd2: cnt[scc] <= cnt[scc] - 1'b1;
            default: ;
          endcase
      end

      for (skk = 0; skk < K; skk = skk + 1) begin
        // channel config / host FIFO ports: 0x10 + 2k cfg, 0x11 + 2k fifo
        if (h_we && h_waddr == 7'h10 + 2 * skk) din_pin[skk] <= h_wdata[3:0];
        if (h_we && h_waddr == 7'h11 + 2 * skk && tx_n[skk] != D) begin
          txf[skk*D + tx_wr[skk]] <= h_wdata[7:0]; tx_wr[skk] <= tx_wr[skk] + 1'b1;
        end
        if (h_re && addr == 7'h12 + 2 * skk && rx_n[skk] != 0) rx_rd[skk] <= rx_rd[skk] + 1'b1;
        if (tick && !halted && dact[skk] == 2'd1) begin
          dsh[skk] <= txf[skk*D + tx_rd[skk]]; tx_rd[skk] <= tx_rd[skk] + 1'b1;
        end
        if (tick && !halted && dact[skk] == 2'd2) dsh[skk] <= {dsh[skk][6:0], pin_s2[din_pin[skk]]};
        if (tick && !halted && dact[skk] == 2'd3) begin
          if (rx_n[skk] == D) rx_ovf[skk] <= 1;
          else begin rxf[skk*D + rx_wr[skk]] <= dsh[skk]; rx_wr[skk] <= rx_wr[skk] + 1'b1; end
        end
        tx_n[skk] <= tx_n[skk] + (h_we && h_waddr == 7'h11 + 2 * skk && tx_n[skk] != D)
                             - (tick && !halted && dact[skk] == 2'd1);
        rx_n[skk] <= rx_n[skk] + (tick && !halted && dact[skk] == 2'd3 && rx_n[skk] != D)
                             - (h_re && addr == 7'h12 + 2 * skk && rx_n[skk] != 0);
      end
    end
  end

  // ------------------------------------------------------------------
  // Read mux
  // ------------------------------------------------------------------
  wire [((P+15)/16)*16-1:0] mark_pad = mark;
  wire [((R+15)/16)*16-1:0] fired_pad = fired_sticky;
  reg [15:0] rd;
  always @* begin
    rd = 16'h0;
    if (addr == 7'h02) rd = {12'h0, rx_ovf[0], f_pinclash, f_overflow, run};
    for (j = 0; j < (P + 15) / 16; j = j + 1)
      if (addr == 7'h03 + j) rd = mark_pad[j*16 +: 16];
    if (addr == 7'h09) rd = pout;
    if (addr == 7'h0A) rd = poe;
    if (addr == 7'h0B) rd = pin_s2;
    for (j = 0; j < C; j = j + 1)
      if (addr == 7'h0C + j) rd = {8'h0, cnt[j]};
    for (j = 0; j < K; j = j + 1)
      if (addr == 7'h12 + 2 * j) rd = {8'h0, rxf[j*D + rx_rd[j]]};
    for (j = 0; j < (R + 15) / 16; j = j + 1)
      if (addr == 7'h1A + j) rd = fired_pad[j*16 +: 16];
  end
  assign rdata = rd;

  assign pins_out = pout;
  assign pins_oe  = poe;
endmodule
