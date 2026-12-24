// Fixed UART, SPI controller and I2C controller, to put beside PetriChip (notes/FIXED-CIRCUITS.md).
// Hand-written, ordinary state machines. Each does what one library net does, clock for clock:
// nets/uart_tx.pn with uart_rx.pn, nets/spi_ctrl.pn, nets/i2c_ctrl.pn. Bit times are constants,
// as in the nets. The host side is a byte port with 4-deep FIFOs, as deep as PetriChip's; there is
// no host SPI port. DEPTH = 0 leaves the FIFOs out (the port then is a one-byte handshake).
`default_nettype none

module fixed_fifo #(parameter DEPTH = 4) (
    input  wire clk, rst_n, push, pop, input wire [7:0] d,
    output wire [7:0] q, output wire empty, full);
  // a push on a full FIFO is taken only if a pop makes room on the same clock
  reg [7:0] mem [0:3]; reg [1:0] wp, rp; reg [2:0] n;
  assign q = mem[rp]; assign empty = n == 0; assign full = n == 3'd4;
  wire do_pop = pop & ~empty, do_push = push & (~full | do_pop);
  integer i;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin wp <= 0; rp <= 0; n <= 0; for (i = 0; i < 4; i = i + 1) mem[i] <= 0; end
    else begin
      if (do_push) begin mem[wp] <= d; wp <= wp + 1'b1; end
      if (do_pop) rp <= rp + 1'b1;
      n <= n + {2'b0, do_push} - {2'b0, do_pop};
    end
endmodule

module fixed_sync (input wire clk, rst_n, d, output reg q, output reg last);
  reg m;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) {last, q, m} <= 3'b0; else {last, q, m} <= {q, m, d};
endmodule

// A FIFO, or with DEPTH = 0 the bare handshake: the byte is taken when `pop` is high.
module fixed_txport #(parameter DEPTH = 4) (
    input wire clk, rst_n, push, pop, input wire [7:0] d,
    output wire [7:0] q, output wire empty, ready);
  generate if (DEPTH == 0) begin : bare
    assign q = d; assign empty = ~push; assign ready = pop;
  end else begin : fifo
    wire full;
    fixed_fifo f (.clk(clk), .rst_n(rst_n), .push(push), .pop(pop), .d(d), .q(q), .empty(empty), .full(full));
    assign ready = ~full;
  end endgenerate
endmodule

// Received bytes. A byte that finds the FIFO full is dropped and sets `overrun`, also when the host reads on that clock.
module fixed_rxport #(parameter DEPTH = 4) (
    input wire clk, rst_n, push, pop, input wire [7:0] d,
    output wire [7:0] q, output wire valid, output reg overrun);
  generate if (DEPTH == 0) begin : bare
    assign q = d; assign valid = push;
    always @(posedge clk or negedge rst_n) if (!rst_n) overrun <= 0;
  end else begin : fifo
    wire full, empty;
    fixed_fifo f (.clk(clk), .rst_n(rst_n), .push(push & ~full), .pop(pop), .d(d), .q(q), .empty(empty), .full(full));
    assign valid = ~empty;
    always @(posedge clk or negedge rst_n) if (!rst_n) overrun <= 0; else if (push & full) overrun <= 1;
  end endgenerate
endmodule

// 8N1 send and receive, least significant bit first, B clocks per bit.
module fixed_uart #(parameter B = 434, DEPTH = 4) (
    input wire clk, rst_n,
    input wire [7:0] tx_data, input wire tx_push, output wire tx_ready,
    output wire [7:0] rx_data, output wire rx_valid, input wire rx_pop, output wire overrun,
    output reg frame_err, input wire clear_err,
    output reg tx, input wire rx);
  localparam W = $clog2(B);
  localparam [W-1:0] FULL = B - 1, STOPT = B - 2, HALF = B / 2 - 1;
  // send
  localparam IDLE = 2'd0, DATA = 2'd1, STOP = 2'd2;
  reg [1:0] ts; reg [W-1:0] tt; reg [7:0] tsr; reg [3:0] tn;
  wire [7:0] tq; wire tempty; wire tload = ts == IDLE && !tempty;
  fixed_txport #(.DEPTH(DEPTH)) tp (.clk(clk), .rst_n(rst_n), .push(tx_push), .pop(tload), .d(tx_data), .q(tq), .empty(tempty), .ready(tx_ready));
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin ts <= IDLE; tt <= 0; tsr <= 0; tn <= 0; tx <= 1; end
    else case (ts)
      IDLE: if (tload) begin tsr <= tq; tx <= 0; tn <= 8; tt <= 0; ts <= DATA; end
      DATA: if (tt == FULL) begin tt <= 0;
              if (tn != 0) begin tx <= tsr[0]; tsr <= tsr >> 1; tn <= tn - 1'b1; end
              else begin tx <= 1; ts <= STOP; end
            end else tt <= tt + 1'b1;
      default: if (tt == STOPT) ts <= IDLE; else tt <= tt + 1'b1;
    endcase
  // receive
  localparam WAIT = 2'd0, START = 2'd1, BITS = 2'd2, CHECK = 2'd3;
  reg [1:0] rs; reg [W-1:0] rt; reg [7:0] rsr; reg [3:0] rn; wire lv, pv;
  fixed_sync s (.clk(clk), .rst_n(rst_n), .d(rx), .q(lv), .last(pv));
  fixed_rxport #(.DEPTH(DEPTH)) rp (.clk(clk), .rst_n(rst_n), .push(rs == CHECK && lv), .pop(rx_pop), .d(rsr), .q(rx_data), .valid(rx_valid), .overrun(overrun));
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin rs <= WAIT; rt <= 0; rsr <= 0; rn <= 0; frame_err <= 0; end
    else begin
      if (clear_err) frame_err <= 0;
      case (rs)
        WAIT: if (!lv && pv) begin rs <= START; rt <= 0; end
        START: if (lv) rs <= WAIT; else if (rt == HALF) begin rs <= BITS; rt <= 0; rn <= 8; end else rt <= rt + 1'b1;
        BITS: if (rt == FULL) begin rt <= 0;
                if (rn != 0) begin rsr <= {lv, rsr[7:1]}; rn <= rn - 1'b1; end else rs <= CHECK;
              end else rt <= rt + 1'b1;
        CHECK: begin rs <= WAIT; if (!lv && !clear_err) frame_err <= 1; end
      endcase
    end
endmodule

// SPI mode 0 controller, most significant bit first, H clocks per half period of SCK.
module fixed_spi #(parameter H = 8, DEPTH = 4) (
    input wire clk, rst_n,
    input wire [7:0] tx_data, input wire tx_push, output wire tx_ready,
    output wire [7:0] rx_data, output wire rx_valid, input wire rx_pop, output wire overrun,
    output reg sck, mosi, cs_n, input wire miso);
  localparam W = $clog2(H);
  localparam [W-1:0] FULL = H - 1;
  localparam IDLE = 3'd0, SETUP = 3'd1, LO = 3'd2, HI = 3'd3, DONE = 3'd4;
  reg [2:0] st; reg [W-1:0] t; reg [7:0] sr; reg [3:0] n; wire lv, unused;
  wire [7:0] q; wire empty; wire load = (st == IDLE || st == DONE) && !empty;
  fixed_sync s (.clk(clk), .rst_n(rst_n), .d(miso), .q(lv), .last(unused));
  fixed_txport #(.DEPTH(DEPTH)) tp (.clk(clk), .rst_n(rst_n), .push(tx_push), .pop(load), .d(tx_data), .q(q), .empty(empty), .ready(tx_ready));
  fixed_rxport #(.DEPTH(DEPTH)) rp (.clk(clk), .rst_n(rst_n), .push(st == HI && t == FULL && n == 0), .pop(rx_pop), .d(sr), .q(rx_data), .valid(rx_valid), .overrun(overrun));
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin st <= IDLE; t <= 0; sr <= 0; n <= 0; sck <= 0; mosi <= 0; cs_n <= 1; end
    else case (st)
      SETUP: begin mosi <= sr[7]; t <= 0; st <= LO; end
      LO: if (t == FULL) begin t <= 0; sck <= 1; sr <= {sr[6:0], lv}; n <= n - 1'b1; st <= HI; end else t <= t + 1'b1;
      HI: if (t == FULL) begin t <= 0; sck <= 0;
            if (n != 0) begin mosi <= sr[7]; st <= LO; end else st <= DONE;
          end else t <= t + 1'b1;
      default: if (load) begin sr <= q; n <= 8; cs_n <= 0; st <= SETUP; end
               else begin cs_n <= 1; st <= IDLE; end
    endcase
endmodule

// I2C controller, write only, with clock stretching and ACK check. Q = a quarter of the SCL period.
// *_low = 1 pulls the wire low, 0 lets it go. After a NACK the FIFO drains until the host clears `err`.
module fixed_i2c #(parameter Q = 125, DEPTH = 4) (
    input wire clk, rst_n,
    input wire [7:0] tx_data, input wire tx_push, output wire tx_ready,
    output reg err, input wire clear_err, output wire busy,
    output reg scl_low, sda_low, input wire scl_in, sda_in);
  localparam W = $clog2(2 * Q);
  localparam [W-1:0] ONE = Q - 1, TWO = 2 * Q - 1;
  localparam IDLE = 4'd0, S1 = 4'd1, LO = 4'd2, SET = 4'd3, RISE = 4'd4, ASET = 4'd5, ARISE = 4'd6,
             ACKED = 4'd7, NSTOP = 4'd8, P1 = 4'd9, P2 = 4'd10, P3 = 4'd11;
  reg [3:0] st; reg [W-1:0] t; reg [7:0] sr; reg [3:0] n; wire scl, sda, u0, sda_was;
  fixed_sync s0 (.clk(clk), .rst_n(rst_n), .d(scl_in), .q(scl), .last(u0));
  fixed_sync s1 (.clk(clk), .rst_n(rst_n), .d(sda_in), .q(sda), .last(sda_was));
  wire [7:0] q; wire empty;
  wire go = st == IDLE && scl && sda && !err && !empty, more = st == ACKED && !empty;
  fixed_txport #(.DEPTH(DEPTH)) tp (.clk(clk), .rst_n(rst_n), .push(tx_push), .pop(go | more | err), .d(tx_data), .q(q), .empty(empty), .ready(tx_ready));
  assign busy = st != IDLE;
  wire [W-1:0] ta = (sda != sda_was) ? {W{1'b0}} : t;   // ARISE: SDA must hold still for the whole wait
  wire one = t == ONE, two = t == TWO;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin st <= IDLE; t <= 0; sr <= 0; n <= 0; err <= 0; scl_low <= 0; sda_low <= 0; end
    else begin
      if (clear_err) err <= 0;
      t <= t + 1'b1;
      case (st)
        IDLE: begin t <= 0; if (go) begin sr <= q; sda_low <= 1; n <= 8; st <= S1; end end
        S1: if (two) begin t <= 0; scl_low <= 1; st <= LO; end
        LO: if (one) begin t <= 0; if (n != 0) begin sda_low <= ~sr[7]; st <= SET; end else begin sda_low <= 0; st <= ASET; end end
        SET: if (one) begin t <= 0; scl_low <= 0; st <= RISE; end
        RISE: if (!scl) t <= 0; else if (two) begin t <= 0; scl_low <= 1; sr <= {sr[6:0], sda}; n <= n - 1'b1; st <= LO; end
        ASET: if (one) begin t <= 0; scl_low <= 0; st <= ARISE; end
        ARISE: if (!scl) t <= 0;
               else if (ta == TWO) begin t <= 0; scl_low <= 1; if (sda) begin err <= 1; st <= NSTOP; end else st <= ACKED; end
               else t <= ta + 1'b1;
        ACKED: if (more) begin t <= 0; sr <= q; n <= 8; st <= LO; end
               else if (one) begin t <= 0; sda_low <= 1; st <= P1; end
        NSTOP: if (one) begin t <= 0; sda_low <= 1; st <= P1; end
        P1: if (one) begin t <= 0; scl_low <= 0; st <= P2; end
        P2: if (!scl) t <= 0; else if (two) begin t <= 0; sda_low <= 0; st <= P3; end
        default: if (two) begin t <= 0; st <= IDLE; end
      endcase
    end
endmodule
