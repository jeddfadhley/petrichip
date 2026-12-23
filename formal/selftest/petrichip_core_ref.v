// SELF-TEST ONLY: a small hand-written PetriChip core, written per-row and
// per-place (generate blocks, real FIFO memories) so it is structured
// differently from formal/petri_props.sv. It exists so the properties,
// the probe/expose flow and the mutants can be shown to PASS on a correct
// design and FAIL on broken ones before lane D's Hardcaml core exists.
// It is not the chip: MISO and register reads are not implemented, and only
// the register side effects the properties need are decoded.
// Internal names equal the probe names (formal/probes.map identity entries).
`default_nettype none
module petrichip_core (clk, rst_n, spi_sck, spi_cs_n, spi_mosi, spi_miso,
                       pins_in, pins_out, pins_oe);
`include "petri_cfg.vh"
  input wire clk, rst_n, spi_sck, spi_cs_n, spi_mosi;
  output wire spi_miso;
  input wire [15:0] pins_in;
  output wire [15:0] pins_out, pins_oe;
  assign spi_miso = 1'b0;

  // ------------------------------------------------------------ host SPI
  reg [2:0] sck_q, cs_q, mosi_q;
  reg [4:0] bitc;
  reg cmd_done, rw;
  reg [15:0] sh;
  reg [6:0] addr;
  reg reg_we, reg_re;
  reg [6:0] reg_addr;
  reg [15:0] reg_wdata;
  wire sck_rise = sck_q[1] && !sck_q[2];
  always @(posedge clk) begin
    sck_q <= {sck_q[1:0], spi_sck}; cs_q <= {cs_q[1:0], spi_cs_n};
    mosi_q <= {mosi_q[1:0], spi_mosi};
    reg_we <= 0; reg_re <= 0;
    if (!rst_n || cs_q[1]) begin
      bitc <= 0; cmd_done <= 0;
    end else if (sck_rise) begin
      sh <= {sh[14:0], mosi_q[1]};
      if (!cmd_done && bitc == 7) begin
        cmd_done <= 1; bitc <= 0; rw <= !sh[6];           // bit 7 = 1: read
        addr <= {sh[5:0], mosi_q[1]};
        if (sh[6]) begin reg_re <= 1; reg_addr <= {sh[5:0], mosi_q[1]}; end
      end else if (cmd_done && bitc == 15) begin
        bitc <= 0; addr <= addr + 1'b1;
        if (rw) begin reg_we <= 1; reg_addr <= addr; reg_wdata <= {sh[14:0], mosi_q[1]}; end
        else begin reg_re <= 1; reg_addr <= addr + 1'b1; end
      end else bitc <= bitc + 1'b1;
    end
  end
  wire wr_ctrl = reg_we && reg_addr == A_CTRL;
  // read side effects act on the word that was read: this core reads FIRED
  // and the RX head at the effect edge itself, so the whole word / always valid
  wire [15:0] rd_word = 16'hFFFF;
  wire rd_valid = 1'b1;

  // --------------------------------------------------------------- state
  reg [R*RB-1:0] cfg_row;          // no reset: the free configuration
  reg [P-1:0] mark;
  reg [T*DW-1:0] age;
  reg ctrl_run, step_pending, hof;
  reg [1:0] faults;
  reg [R-1:0] fired;
  reg [15:0] s1, pin_s, pin_p;
  reg [15:0] pin_out, pin_oe;
  reg [NC*CW-1:0] cnt_val, cnt_rld;
  reg [K*W-1:0] ch_sr;
  reg [K*5-1:0] ch_cfg;
  reg [K*NB-1:0] ch_tx_n, ch_rx_n;
  reg [K-1:0] ch_ovr;
  reg [SELB-1:0] row_sel;         // 8 bits like the Hardcaml core: wraps
  reg [RPB-1:0] row_ptr;
  reg [W-1:0] txm [0:K*D-1];
  reg [W-1:0] rxm [0:K*D-1];
  reg [K*4-1:0] tx_rp, tx_wp, rx_wp;
  assign pins_out = pin_out;
  assign pins_oe = pin_oe;
  wire run_en = ctrl_run || step_pending;

  wire [K*W-1:0] ch_tx_head;
  wire [K-1:0] dbit;
  genvar g, q;
  generate for (g = 0; g < K; g = g + 1) begin : chg
    assign ch_tx_head[g*W +: W] = txm[g*D + tx_rp[g*4 +: 4]];
    assign dbit[g] = ch_cfg[g*5 + 4] ? ch_sr[g*W + W - 1] : ch_sr[g*W];
  end endgenerate

  // -------------------------------------------------------- per-row logic
  wire [R-1:0] enabled, ready, fire;
  wire [R*P-1:0] in_m, out_m;
  generate for (g = 0; g < R; g = g + 1) begin : row
    wire [RB-1:0] w = cfg_row[g*RB +: RB];
    wire [P-1:0] inm = w[O_IN +: W_IN];
    assign in_m[g*P +: P] = inm;
    assign out_m[g*P +: P] = w[O_OUT +: W_OUT];
    wire [PB-1:0] t0 = w[O_T0_IDX +: W_T0_IDX], t1 = w[O_T1_IDX +: W_T1_IDX];
    wire t0ok = !w[O_T0_VALID] || (t0 < P && mark[t0] != w[O_T0_POL]);
    wire t1ok = !w[O_T1_VALID] || (t1 < P && mark[t1] != w[O_T1_POL]);
    wire [3:0] g0p = w[O_PG0_PIN +: 4], g1p = w[O_PG1_PIN +: 4];
    wire [2:0] g0m = w[O_PG0_MODE +: 3], g1m = w[O_PG1_MODE +: 3];
    wire g0ok = g0m == 0 || (g0m == 1 && pin_s[g0p]) || (g0m == 2 && !pin_s[g0p]) ||
                (g0m == 3 && pin_s[g0p] && !pin_p[g0p]) || (g0m == 4 && !pin_s[g0p] && pin_p[g0p]);
    wire g1ok = g1m == 0 || (g1m == 1 && pin_s[g1p]) || (g1m == 2 && !pin_s[g1p]) ||
                (g1m == 3 && pin_s[g1p] && !pin_p[g1p]) || (g1m == 4 && !pin_s[g1p] && pin_p[g1p]);
    wire [CB-1:0] cc = w[O_CG_CTR +: W_CG_CTR];
    wire [1:0] cm = w[O_CG_MODE +: 2];
    wire cz = cc >= NC ? 1'b1 : cnt_val[cc*CW +: CW] == 0;
    wire cok = cm == 0 || (cm == 1 && cz) || (cm == 2 && !cz);
    wire [KB-1:0] kc = w[O_DA_CHAN +: W_DA_CHAN];
    wire [1:0] dg = w[O_DG_MODE +: 2], da = w[O_DA_MODE +: 2];
    wire kv = kc < K;
    wire txe = kv ? ch_tx_n[kc*NB +: NB] == 0 : 1'b1;
    wire bk = kv ? dbit[kc] : 1'b0;
    wire dok = (dg == 0 && da != 1) ||
               (kv && (dg != 1 || bk) && (dg != 2 || !bk) && (dg != 3 || txe) && (da != 1 || !txe));
    assign enabled[g] = run_en && inm != 0 && (inm & ~mark) == 0 && t0ok && t1ok
                        && g0ok && g1ok && cok && dok;
    if (g < T) begin : timed
      wire [DW-1:0] dl = w[O_DELAY +: DW];
      assign ready[g] = enabled[g] && age[g*DW +: DW] == dl;
      always @(posedge clk)
        if (!rst_n) age[g*DW +: DW] <= 0;
        else if (run_en) age[g*DW +: DW] <= (enabled[g] && age[g*DW +: DW] < dl)
                                            ? age[g*DW +: DW] + 1'b1 : {DW{1'b0}};
    end else begin : imm
      assign ready[g] = enabled[g];
    end
  end endgenerate

  // conflict: per place, a prefix OR over rows of (ready & IN)
  wire [(R+1)*P-1:0] pre;
  assign pre[P-1:0] = 0;
  generate for (g = 0; g < R; g = g + 1) begin : cf
    assign pre[(g+1)*P +: P] = pre[g*P +: P] | (ready[g] ? in_m[g*P +: P] : {P{1'b0}});
    assign fire[g] = ready[g] && (pre[g*P +: P] & in_m[g*P +: P]) == 0;
  end endgenerate

  // -------------------------------------------------- step (sequential)
  reg [P-1:0] cons, prod, mk;
  reg ovf, pcl;
  reg [15:0] used, po, poe;
  reg [NC-1:0] cu; reg [K-1:0] ku;
  reg [1:0] kop [0:K-1];
  reg [RB-1:0] rw_v;
  reg [3:0] pn; reg [2:0] pm; reg bt;
  integer r, s, k, c;
  always @(posedge clk) begin
    s1 <= pins_in; pin_s <= s1; pin_p <= pin_s;
    if (!rst_n) begin
      ctrl_run <= 0; step_pending <= 0; hof <= 0; mark <= 0; faults <= 0; fired <= 0;
      pin_out <= 0; pin_oe <= 0; cnt_val <= 0; cnt_rld <= 0; ch_tx_n <= 0; ch_rx_n <= 0;
      ch_ovr <= 0; row_sel <= 0; row_ptr <= 0; tx_rp <= 0; tx_wp <= 0; rx_wp <= 0;
      ch_sr <= 0; ch_cfg <= 0; s1 <= 0; pin_s <= 0; pin_p <= 0;
    end else begin
      cons = 0; prod = 0; ovf = 0; pcl = 0; used = 0; cu = 0; ku = 0;
      po = pin_out; poe = pin_oe;
      if (reg_we && reg_addr == A_PIN_OUT) po = reg_wdata;
      if (reg_we && reg_addr == A_PIN_OE) poe = reg_wdata;
      for (k = 0; k < K; k = k + 1) kop[k] = 0;
      for (r = 0; r < R; r = r + 1) if (fire[r]) begin
        rw_v = cfg_row[r*RB +: RB];
        ovf = ovf | ((prod & rw_v[O_OUT +: W_OUT]) != 0);
        cons = cons | rw_v[O_IN +: W_IN];
        prod = prod | rw_v[O_OUT +: W_OUT];
        k = rw_v[O_DA_CHAN +: W_DA_CHAN];
        bt = k < K ? dbit[k] : 1'b0;
        for (s = 0; s < 2; s = s + 1) begin
          pn = rw_v[(s ? O_PA1_PIN : O_PA0_PIN) +: 4];
          pm = rw_v[(s ? O_PA1_MODE : O_PA0_MODE) +: 3];
          if (pm != 0) begin
            if (used[pn]) pcl = 1;
            else begin
              used[pn] = 1;
              if (pm == 1 || pm == 2 || pm == 3 || pm == 4) poe[pn] = 1;
              if (pm == 1) po[pn] = 1;
              if (pm == 2) po[pn] = 0;
              if (pm == 3) po[pn] = !po[pn];
              if (pm == 4) po[pn] = bt;
              if (pm == 5) poe[pn] = 0;
              if (pm == 6) begin po[pn] = 0; poe[pn] = !bt; end
            end
          end
        end
        c = rw_v[O_CA_CTR +: W_CA_CTR];
        if (c < NC && !cu[c] && (rw_v[O_CA_MODE +: 2] == 1 || rw_v[O_CA_MODE +: 2] == 2)) begin
          cu[c] = 1;
          cnt_val[c*CW +: CW] <= rw_v[O_CA_MODE +: 2] == 1 ? cnt_rld[c*CW +: CW]
                                                          : cnt_val[c*CW +: CW] - 1'b1;
        end
        if (k < K && !ku[k] && rw_v[O_DA_MODE +: 2] != 0) begin
          ku[k] = 1; kop[k] = rw_v[O_DA_MODE +: 2];
        end
      end
      ovf = ovf | ((prod & mark & ~cons) != 0);
      pin_out <= po; pin_oe <= poe;
      fired <= fired | fire;
      for (k = 0; k < FW; k = k + 1)
        if (reg_re && reg_addr == A_FIRED + k)
          for (r = 16*k; r < 16*k + 16 && r < R; r = r + 1) if (!fire[r]) fired[r] <= 0;
      // marking and host token writes
      mk = (mark & ~cons) | prod;
      for (k = 0; k < MW; k = k + 1) for (r = 16*k; r < 16*k + 16 && r < P; r = r + 1) begin
        if (reg_we && reg_addr == A_MARK + k && !run_en) mk[r] = reg_wdata[r - 16*k];
        if (reg_we && reg_addr == A_TOKEN_SET + k && reg_wdata[r - 16*k]) mk[r] = 1;
        if (reg_we && reg_addr == A_TOKEN_CLR + k && reg_wdata[r - 16*k]) mk[r] = 0;
      end
      mark <= mk;
      // faults, CTRL
      faults <= clr_f ? 2'b00 : faults | {pcl, ovf};
      step_pending <= wr_ctrl && reg_wdata[1] && !reg_wdata[0];
      if (wr_ctrl) begin ctrl_run <= reg_wdata[0]; hof <= reg_wdata[2]; end
      else if (hof && (faults != 0 || pcl || ovf)) ctrl_run <= 0;
      // counters' reloads
      for (c = 0; c < NC; c = c + 1)
        if (reg_we && reg_addr == A_COUNTER + c) cnt_rld[c*CW +: CW] <= reg_wdata[CW-1:0];
      // channels: engine op, then host push / pop
      for (k = 0; k < K; k = k + 1) begin
        if (kop[k] == 1 && ch_tx_n[k*NB +: NB] != 0) begin
          ch_sr[k*W +: W] <= ch_tx_head[k*W +: W];
          tx_rp[k*4 +: 4] <= tx_rp[k*4 +: 4] == D - 1 ? 4'd0 : tx_rp[k*4 +: 4] + 1'b1;
        end
        if (kop[k] == 2)
          ch_sr[k*W +: W] <= ch_cfg[k*5 + 4] ? {ch_sr[k*W +: W-1], pin_s[ch_cfg[k*5 +: 4]]}
                                             : {pin_s[ch_cfg[k*5 +: 4]], ch_sr[k*W + 1 +: W-1]};
        if (kop[k] == 3 && ch_rx_n[k*NB +: NB] < D) begin
          rxm[k*D + rx_wp[k*4 +: 4]] <= ch_sr[k*W +: W];
          rx_wp[k*4 +: 4] <= rx_wp[k*4 +: 4] == D - 1 ? 4'd0 : rx_wp[k*4 +: 4] + 1'b1;
        end
        ch_ovr[k] <= clr_f ? 1'b0 : ch_ovr[k] | (kop[k] == 3 && ch_rx_n[k*NB +: NB] >= D);
        if (reg_we && reg_addr == A_CHAN + 2*k) ch_cfg[k*5 +: 5] <= reg_wdata[4:0];
        begin : fifo
          reg [NB-1:0] t, x;
          t = ch_tx_n[k*NB +: NB] - (kop[k] == 1 && ch_tx_n[k*NB +: NB] != 0);
          if (reg_we && reg_addr == A_CHAN + 2*k + 1 && t < D) begin
            txm[k*D + tx_wp[k*4 +: 4]] <= reg_wdata[W-1:0];
            tx_wp[k*4 +: 4] <= tx_wp[k*4 +: 4] == D - 1 ? 4'd0 : tx_wp[k*4 +: 4] + 1'b1;
            t = t + 1'b1;
          end
          ch_tx_n[k*NB +: NB] <= t;
          x = ch_rx_n[k*NB +: NB] + (kop[k] == 3 && ch_rx_n[k*NB +: NB] < D);
          if (reg_re && reg_addr == A_CHAN + 2*k + 1 && ch_rx_n[k*NB +: NB] != 0) x = x - 1'b1;
          ch_rx_n[k*NB +: NB] <= x;
        end
      end
      // row loading
      if (reg_we && reg_addr == A_ROW_SEL) begin row_sel <= reg_wdata[SELB-1:0]; row_ptr <= 0; end
      if ((reg_we || reg_re) && reg_addr == A_ROW_DATA) begin
        if (row_ptr >= RW - 1) begin row_ptr <= 0; row_sel <= row_sel + 1'b1; end
        else row_ptr <= row_ptr + 1'b1;
      end
    end
    // config rows: written only by ROW_DATA, never reset
    if (rst_n && reg_we && reg_addr == A_ROW_DATA)
      for (r = 0; r < R; r = r + 1) if (row_sel == r) begin
        rw_v = cfg_row[r*RB +: RB];
        for (k = 0; k < RW; k = k + 1) if (row_ptr == k) rw_v[k*16 +: 16] = reg_wdata;
        if (r >= T) rw_v[O_DELAY +: W_DELAY] = 0;
        cfg_row[r*RB +: RB] <= rw_v;
      end
  end
  wire clr_f = wr_ctrl && reg_wdata[3];
endmodule
