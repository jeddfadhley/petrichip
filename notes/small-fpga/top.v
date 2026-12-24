// UART send and receive, SPI controller and I2C controller from fixed.v behind one SPI host port.
// Host: SPI mode 0, most significant bit first, SCK at most clk/8. CS_N low, a command byte
// {1 = read, 0 = write, address[6:0]}, then any number of bytes to or from that address.
// STATUS comes out during the command byte.
//
//   0 read   STATUS  {0, crc_ok, i2c_busy, i2c_ready, spi_rx, spi_ready, uart_rx, uart_ready}
//   1 read   ERRORS  {4'b0, i2c_nack, spi_overrun, uart_overrun, uart_frame}
//     write          bit 0 clears uart_frame, bit 3 clears i2c_nack
//   2 write/read     UART send / receive queue       3 write/read  SPI send / receive queue
//   4 write          I2C send queue
//   5 write  bit 0: end of a UART frame, send its CRC (CRC = 1); bit 1: start a new receive CRC
`default_nettype none

module top #(
    parameter B = 434,        // UART: clocks per bit, 50 MHz / 115200
    parameter H = 8,          // SPI: clocks per half period of SCK
    parameter Q = 125,        // I2C: clocks per quarter period of SCL
    parameter CRC = 0) (      // 1: CRC-16/MODBUS over the UART
    input  wire clk, rst_n,
    input  wire host_cs_n, host_sck, host_mosi, output wire host_miso,
    output wire utx, input wire urx,
    output wire sck, mosi, cs_n, input wire miso,
    inout  wire scl, sda);

  wire [6:0] addr; wire wr, rd; wire [7:0] wdata; reg [7:0] rdata;
  wire [7:0] status, errors, urx_data, srx_data;
  wire ut_ready, ur_valid, st_ready, sr_valid, i_ready, i_busy, u_over, u_frame, s_over, i_err;
  wire scl_low, sda_low;
  host_spi host (.clk(clk), .rst_n(rst_n), .cs_n(host_cs_n), .sck(host_sck), .mosi(host_mosi), .miso(host_miso),
                 .status(status), .addr(addr), .wr(wr), .wdata(wdata), .rd(rd), .rdata(rdata));

  wire u_push, u_ready, crc_ok; wire [7:0] u_data;
  wire u_pop = rd && addr == 2;
  assign status = {1'b0, crc_ok, i_busy, i_ready, sr_valid, st_ready, ur_valid, ut_ready};
  assign errors = {4'b0, i_err, s_over, u_over, u_frame};
  always @* case (addr)
    7'd0: rdata = status;
    7'd1: rdata = errors;
    7'd2: rdata = urx_data;
    7'd3: rdata = srx_data;
    default: rdata = 8'h00;
  endcase

  generate if (CRC) begin : g
    // Send: the CRC follows each byte the queue takes; the frame end puts its two bytes, low first, in the queue.
    wire [15:0] tc, rc; reg [1:0] tail; wire tbusy, rbusy;
    wire take = wr && addr == 2 && ut_ready;
    assign ut_ready = u_ready && tail == 0 && !tbusy;
    assign u_push = take || (tail != 0 && !tbusy && u_ready);
    assign u_data = tail == 2 ? tc[7:0] : tail == 1 ? tc[15:8] : wdata;
    wire tdone = tail == 1 && u_push;
    always @(posedge clk or negedge rst_n)
      if (!rst_n) tail <= 0;
      else if (wr && addr == 5 && wdata[0] && tail == 0) tail <= 2;
      else if (tail != 0 && u_push) tail <= tail - 1'b1;
    crc16 ct (.clk(clk), .rst_n(rst_n), .init(tdone), .push(take), .d(wdata), .crc(tc), .busy(tbusy));
    // Receive: over the bytes the host reads. A whole frame with its CRC leaves zero.
    crc16 cr (.clk(clk), .rst_n(rst_n), .init(wr && addr == 5 && wdata[1]), .push(u_pop && ur_valid), .d(urx_data), .crc(rc), .busy(rbusy));
    assign crc_ok = rc == 0 && !rbusy;
  end else begin : g
    assign ut_ready = u_ready; assign u_push = wr && addr == 2; assign u_data = wdata; assign crc_ok = 0;
  end endgenerate

  fixed_uart #(.B(B)) uart (.clk(clk), .rst_n(rst_n), .tx_data(u_data), .tx_push(u_push), .tx_ready(u_ready),
    .rx_data(urx_data), .rx_valid(ur_valid), .rx_pop(u_pop), .overrun(u_over), .frame_err(u_frame),
    .clear_err(wr && addr == 1 && wdata[0]), .tx(utx), .rx(urx));
  fixed_spi #(.H(H)) spi (.clk(clk), .rst_n(rst_n), .tx_data(wdata), .tx_push(wr && addr == 3), .tx_ready(st_ready),
    .rx_data(srx_data), .rx_valid(sr_valid), .rx_pop(rd && addr == 3), .overrun(s_over),
    .sck(sck), .mosi(mosi), .cs_n(cs_n), .miso(miso));
  fixed_i2c #(.Q(Q)) i2c (.clk(clk), .rst_n(rst_n), .tx_data(wdata), .tx_push(wr && addr == 4), .tx_ready(i_ready),
    .err(i_err), .clear_err(wr && addr == 1 && wdata[3]), .busy(i_busy),
    .scl_low(scl_low), .sda_low(sda_low), .scl_in(scl), .sda_in(sda));
  assign scl = scl_low ? 1'b0 : 1'bz;
  assign sda = sda_low ? 1'b0 : 1'bz;
endmodule

// `wr` or `rd` is high for one clock after each data byte. A read shows `rdata` at the fall of SCK
// before its first bit; `rd` then takes it from the queue once all 8 bits have gone.
module host_spi (
    input wire clk, rst_n, cs_n, sck, mosi, output wire miso,
    input wire [7:0] status, output reg [6:0] addr, output reg wr, rd, output wire [7:0] wdata, input wire [7:0] rdata);
  wire cs, u0, ck, ck_was, d, u1;
  fixed_sync s0 (.clk(clk), .rst_n(rst_n), .d(~cs_n), .q(cs), .last(u0));   // not selected after reset
  fixed_sync s1 (.clk(clk), .rst_n(rst_n), .d(sck), .q(ck), .last(ck_was));
  fixed_sync s2 (.clk(clk), .rst_n(rst_n), .d(mosi), .q(d), .last(u1));
  reg [2:0] n; reg cmd, reading; reg [7:0] in, out;
  assign miso = out[7]; assign wdata = in;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin n <= 0; cmd <= 1; reading <= 0; in <= 0; out <= 0; addr <= 0; wr <= 0; rd <= 0; end
    else begin
      wr <= 0; rd <= 0;
      if (!cs) begin n <= 0; cmd <= 1; out <= status; end
      else if (ck && !ck_was) begin
        in <= {in[6:0], d}; n <= n + 1'b1;
        if (n == 7) begin
          cmd <= 0;
          if (cmd) {reading, addr} <= {in[6:0], d}; else begin wr <= !reading; rd <= reading; end
        end
      end else if (!ck && ck_was) out <= (n == 0 && !cmd) ? rdata : {out[6:0], 1'b0};
    end
endmodule

// CRC-16/MODBUS: polynomial 8005 reflected, starts at FFFF. One bit per clock.
module crc16 (input wire clk, rst_n, init, push, input wire [7:0] d, output reg [15:0] crc, output wire busy);
  reg [3:0] n;
  assign busy = n != 0;
  always @(posedge clk or negedge rst_n)
    if (!rst_n) begin crc <= 16'hFFFF; n <= 0; end
    else if (init) begin crc <= 16'hFFFF; n <= 0; end
    else if (push) begin crc <= crc ^ {8'h00, d}; n <= 8; end
    else if (busy) begin crc <= (crc >> 1) ^ (crc[0] ? 16'hA001 : 16'h0000); n <= n - 1'b1; end
endmodule
`default_nettype wire
