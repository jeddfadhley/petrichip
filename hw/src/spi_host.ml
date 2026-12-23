(* Host SPI target (Chronium's wire format): mode 0, MSB first, CS_N low,
   command byte {R/W, addr[6:0]} (1 = read), then 16-bit words with address
   auto-increment (except at stream addresses, [no_inc]). SCK, CS_N and MOSI
   are oversampled through two flops, so SCK must be at most clk/8.

   [wr] pulses (with [addr], [wr_data]) when a written word completes.
   [rd_load] pulses when the next read word is latched from [rd_data] at
   [addr]; [rd_done] pulses (with [addr]) when a read word has been fully
   clocked out, which is when read side effects (FIFO pop, FIRED clear)
   happen, so an aborted read loses nothing. *)

open! Base
open! Hardcaml
open! Signal

module I = struct
  type 'a t =
    { clk : 'a
    ; clear : 'a
    ; sck : 'a
    ; cs_n : 'a
    ; mosi : 'a
    ; rd_data : 'a [@bits 16]
    ; no_inc : 'a
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { miso : 'a
    ; addr : 'a [@bits 7]
    ; wr : 'a
    ; wr_data : 'a [@bits 16]
    ; rd_load : 'a
    ; rd_done : 'a
    }
  [@@deriving hardcaml]
end

let create _scope (i : _ I.t) =
  let spec = Reg_spec.create ~clock:i.clk ~clear:i.clear () in
  let r ?(enable = vdd) n d = reg spec ~enable d -- n in
  let sync n x = r (n ^ "_s2") (r (n ^ "_s1") x) in
  let sck = sync "sck" i.sck in
  let sck_prev = r "sck_s3" sck in
  let active = sync "cs" ~:(i.cs_n) in
  let mosi = sync "mosi" i.mosi in
  let rise = active &: (sck &: ~:sck_prev) in
  let fall = active &: (~:sck &: sck_prev) in
  let data_phase = wire 1
  and bitcnt = wire 4
  and rx = wire 16
  and tx = wire 16
  and rw = wire 1
  and addr = wire 7
  and load_pending = wire 1 in
  let rxn = concat_msb [ rx.:[14, 0]; mosi ] in
  let cmd_done = rise &: (~:data_phase &: (bitcnt ==:. 7)) in
  let word_done = rise &: (data_phase &: (bitcnt ==:. 15)) in
  let wr = word_done &: ~:rw in
  let rd_done = word_done &: rw in
  data_phase <== r "data_phase" (active &: (data_phase |: cmd_done));
  bitcnt
  <== r "bitcnt" (mux2 active (mux2 rise (mux2 cmd_done (zero 4) (bitcnt +:. 1)) bitcnt) (zero 4));
  rx <== r "rx" ~enable:rise rxn;
  rw <== r "rw" ~enable:cmd_done rxn.:(7);
  addr
  <== r
        "addr"
        (mux2 cmd_done rxn.:[6, 0] (mux2 (word_done &: ~:(i.no_inc)) (addr +:. 1) addr));
  load_pending <== r "load_pending" ((cmd_done &: rxn.:(7)) |: rd_done);
  let rd_load = load_pending in
  tx
  <== r
        "tx"
        (mux2
           active
           (mux2
              rd_load
              i.rd_data
              (mux2 (fall &: (data_phase &: (bitcnt <>:. 0))) (concat_msb [ tx.:[14, 0]; gnd ]) tx))
           (zero 16));
  { O.miso = tx.:(15); addr; wr; wr_data = rxn; rd_load; rd_done }
;;

let hierarchical scope i =
  let module H = Hierarchy.In_scope (I) (O) in
  H.hierarchical ~scope ~name:"petrichip_spi" create i
;;
