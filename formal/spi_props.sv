// Host SPI framing (hw/src/spi_host.ml, module petrichip_spi), checked on that
// module alone by formal/unit.sh. Every input is free: SCK, CS_N and MOSI may
// do anything on any clock, reset may come at any time, rd_data and the
// stream-address set are arbitrary. The run starts in reset, so BMC base case
// + k-induction is an unbounded proof over every host behaviour.
//
// The reference is written from SPEC 1.4, not from the RTL: it counts SCK
// rising edges since CS_N fell (n = 0..7 command bits, 8..23 data bits, then
// back to 8) and files each MOSI bit by its index, MSB first.
//
// p_* are the properties; h_* are lemmas tying the module's registers to the
// reference (they make the induction go through and are left out, NO_LEMMAS,
// when a mutant is run: only a p_* may kill it).
`default_nettype none
module spi_top (input wire clk, input wire clear, input wire sck, input wire cs_n,
                input wire mosi, input wire [15:0] rd_data);
  (* anyconst *) wire [127:0] stream;       // which addresses do not auto-increment
  wire miso, wr, rd_load, rd_done;
  wire [6:0] addr;
  wire [15:0] wr_data;
  wire no_inc = stream[addr];
  wire data_phase, rw;
  wire [3:0] bitcnt;
  wire [15:0] rx, tx;
  petrichip_spi dut (.clk(clk), .clear(clear), .sck(sck), .cs_n(cs_n), .mosi(mosi),
      .rd_data(rd_data), .no_inc(no_inc), .miso(miso), .addr(addr), .wr(wr),
      .wr_data(wr_data), .rd_load(rd_load), .rd_done(rd_done),
      .data_phase(data_phase), .rw(rw), .bitcnt(bitcnt), .rx(rx), .tx(tx));

  reg f_init = 1;
  always @(posedge clk) f_init <= 0;
  always @* if (f_init) assume (clear);

  // the pins as sampled 1, 2, 3 clocks ago (c = CS active)
  reg s1, s2, s3, c1, c2, m1, m2;
  always @(posedge clk or posedge clear)
    if (clear) {s1, s2, s3, c1, c2, m1, m2} <= 0;
    else {s1, s2, s3, c1, c2, m1, m2} <= {sck, s1, s2, !cs_n, c1, mosi, m1};
  wire rise = c2 && s2 && !s3;              // an SCK rising edge inside a frame

  // the reference frame decoder
  reg [4:0] n;                              // position of the next bit, 0..23
  reg [7:0] cmd;                            // {R/W, addr[6:0]}
  reg [15:0] dw;                            // data bits of the current word
  reg [6:0] w;                              // words completed in this frame (mod 128)
  reg [6:0] a;                              // address of the current word
  reg stuck;                                // a word of this frame was at a stream address
  reg more;                                 // this frame has completed a word (w wraps)
  reg e_load;                               // a read word is latched on this clock
  wire last = rise && n == 23;
  always @(posedge clk or posedge clear)
    if (clear) begin
      n <= 0; cmd <= 0; dw <= 0; w <= 0; a <= 0; stuck <= 0; more <= 0; e_load <= 0;
    end else begin
      e_load <= (rise && n == 7 && cmd[7]) || (last && cmd[7]);
      if (!c2) n <= 0;                      // CS high: the frame is over, whole or not
      else if (rise) begin
        n <= n == 23 ? 5'd8 : n + 1'b1;
        if (n < 8) cmd[7 - n] <= m2; else dw[23 - n] <= m2;
        if (n == 7) begin a <= {cmd[6:1], m2}; w <= 0; stuck <= 0; more <= 0; end
        if (n == 23) begin
          w <= w + 1'b1; more <= 1;
          if (stream[a]) stuck <= 1; else a <= a + 1'b1;
        end
      end
    end

  // clocks since the last write strobe (63 = 63 or more)
  reg [5:0] gap;
  always @(posedge clk or posedge clear)
    if (clear) gap <= 63;
    else if (wr) gap <= 1;
    else if (gap != 63) gap <= gap + 1'b1;

  // the host's side of a read: pn counts SCK rising edges at the pin, word is
  // the value the chip latched for the current read word
  reg [4:0] pn;
  reg [15:0] word;
  always @(posedge clk or posedge clear)
    if (clear) begin pn <= 0; word <= 0; end
    else begin
      if (rd_load) word <= rd_data;
      if (cs_n) pn <= 0;
      else if (sck && !s1) pn <= pn == 23 ? 5'd8 : pn + 1'b1;
    end
  wire pin_rise = !cs_n && sck && !s1 && c1;
  wire low3 = !s1 && !s2 && !s3;            // SCK was low for the last three clocks
  reg [1:0] hold;                           // clocks since a data-bit rising edge at the pin
  reg bit_;
  always @(posedge clk or posedge clear)
    if (clear) begin hold <= 0; bit_ <= 0; end
    else if (pin_rise && low3 && pn >= 8) begin hold <= 3; bit_ <= miso; end
    else if (hold != 0) hold <= hold - 1'b1;

  always @(posedge clk) if (!clear) begin
    // a word completes exactly on the 24th, 40th, ... rising edge of a frame,
    // as a write or a read by the command bit, and at no other time
    p_frame: assert (wr == (last && !cmd[7]) && rd_done == (last && cmd[7]));
    // the command's 7 address bits, plus one per word, except at stream addresses
    if (wr || rd_done || rd_load) p_addr: assert (addr == a);
    if ((wr || rd_done) && !stuck) p_addr_inc: assert (addr == cmd[6:0] + w);
    // a written word is the 16 MOSI bits of that word, MSB first
    if (wr) p_wdata: assert (wr_data == {dw[15:1], m2});
    // a read word is latched once: the clock after the command or the previous word
    p_load: assert (rd_load == e_load);
    // with CS high (after the synchroniser) nothing completes
    if (!c2) p_abort: assert (!wr && !rd_done);
    // two writes are at least 32 clocks apart, whatever SCK does. The latch
    // config (regs.ml) needs 3: this discharges the assumption in petri_props.sv
    if (wr) p_wr_space: assert (gap >= 32);
    p_onehot: assert (!(wr && rd_done));
    // at the pin: when the host raises SCK for data bit i (0 = first) after at
    // least three low clocks, MISO already shows bit 15-i of the latched word...
    if (pin_rise && low3 && pn >= 8 && cmd[7]) p_miso: assert (miso == word[23 - pn]);
    // ...and holds it for three more clocks
    if (hold != 0 && cmd[7] && c2) p_miso_hold: assert (miso == bit_);
`ifndef NO_LEMMAS
    h_n: assert (n <= 23 && pn <= 23 && data_phase == (n >= 8)
                 && bitcnt == (n >= 8 ? n - 5'd8 : n));
    h_cmd: assert (n >= 8 || ((rx ^ (cmd >> (8 - n))) & ((16'd1 << n) - 1)) == 0);
    h_dw: assert (n < 8 || ((rx ^ (dw >> (24 - n))) & ((16'd1 << (n - 8)) - 1)) == 0);
    h_rw: assert (n < 8 || rw == cmd[7]);
    h_addr: assert (addr == a);
    h_inc: assert (n < 8 || stuck || a == cmd[6:0] + w);
    h_load: assert (!e_load || (s3 && (n == 8 || n == 0)));
    h_gap: assert (gap >= 1 && (gap == 63 || gap >= 2 * (n >= 8 && more ? n - 5'd8 : n) + 1 + !s3));
    h_pn: assert (c1 ? pn == wrap((c2 ? n + (s2 && !s3) : 5'd0) + (s1 && !s2)) : pn == 0);
    h_tx: assert (!(c2 && n >= 8 && cmd[7] && !e_load) || tx == word << (n == 8 ? 0 : s3 ? n - 9 : n - 8));
`endif
  end
  function automatic [4:0] wrap(input [5:0] x); wrap = x >= 24 ? x - 16 : x; endfunction

`ifdef COVER
  reg [6:0] nw = 0;                         // words completed since CS fell
  always @(posedge clk) begin
    if (clear || !c2) nw <= 0; else if (wr || rd_done) nw <= nw + 1'b1;
    c_write2: cover (!clear && wr && nw == 1 && addr == cmd[6:0] + 7'd1);
    c_read2: cover (!clear && rd_done && nw == 1);
    c_miso: cover (!clear && pin_rise && low3 && pn == 10 && cmd[7] && miso);
    c_abort_then_write: cover (!clear && wr && ab);
  end
  reg ab = 0;                               // a frame was cut inside a data word
  always @(posedge clk) if (!clear && !c2 && n > 8) ab <= 1;
`endif
endmodule
