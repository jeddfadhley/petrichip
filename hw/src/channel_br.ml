(* A data channel with the SPEC 1.5 bridge (built instead of [Channel] when
   Config.bridge or Config.fault_capture; without bridge, bit 5 is not
   stored and nothing is bridged). Same shift register and FIFOs as channel.ml, plus:

   - D_CFG bit 5 (bridge). When set (and the channel has a partner k^1,
     [peer_ok]), PUSH sends the shift register to the partner's TX FIFO
     ([br_out_valid], [br_out_data]) instead of this channel's RX FIFO.
   - The TX FIFO also takes the partner's bridged push ([br_in_valid],
     [br_in_data]). That push wins over a host D_FIFO write on the same
     clock (the host byte is dropped). As for a host push, a full FIFO
     accepts it when LOAD pops on the same clock ([tx_accept]).
   - A bridged push the partner cannot take ([peer_accept] low) is dropped
     and sets overrun, like PUSH into a full RX FIFO. [drop] is that event
     this clock, for FAULT_INFO. *)

open! Base
open! Hardcaml
open! Signal

module Make (C : Config.S) = struct
  module Ch = Channel.Make (C)
  module L = Layout.Make (C)

  module I = struct
    type 'a t =
      { clk : 'a
      ; clear : 'a
      ; clr_fault : 'a
      ; lvl : 'a [@bits 16]
      ; op_valid : 'a
      ; op_mode : 'a [@bits 2]
      ; cfg_we : 'a
      ; host_data : 'a [@bits 16]
      ; tx_push : 'a
      ; rx_pop : 'a
      ; peer_ok : 'a
      ; peer_accept : 'a
      ; br_in_valid : 'a
      ; br_in_data : 'a [@bits 8]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { endbit : 'a
      ; tx_empty : 'a
      ; tx_full : 'a
      ; rx_empty : 'a
      ; rx_full : 'a
      ; rx_head : 'a [@bits 8]
      ; overrun : 'a
      ; cfg : 'a [@bits L.chan_cfg_bits]
      ; tx_accept : 'a
      ; br_out_valid : 'a
      ; br_out_data : 'a [@bits 8]
      ; drop : 'a
      ; tx_n : 'a [@bits Layout.clog2 C.fifo_depth + 1]
      ; rx_n : 'a [@bits Layout.clog2 C.fifo_depth + 1]
      }
    [@@deriving hardcaml]
  end

  let create _scope (i : _ I.t) =
    let spec = Reg_spec.create ~clock:i.clk ~reset:i.clear () in
    let cfg = reg spec ~enable:i.cfg_we i.host_data.:[L.chan_cfg_bits - 1, 0] -- "cfg" in
    let msb = cfg.:(4) in
    (* also built for fault_capture without the bridge, for the drop event *)
    let bridged = if C.bridge then cfg.:(5) &: i.peer_ok else gnd in
    let inb = mux cfg.:[3, 0] (Util.bits_lsb i.lvl) in
    let sh = wire 8 in
    let endbit = mux2 msb sh.:(7) sh.:(0) in
    let op m = i.op_valid &: (i.op_mode ==:. m) in
    let load = op Layout.Enc.da_load
    and shift = op Layout.Enc.da_shift
    and push = op Layout.Enc.da_push in
    let tx_din = mux2 i.br_in_valid i.br_in_data i.host_data.:[7, 0] in
    let tx_empty, tx_full, tx_head, tx_n =
      Ch.fifo
        ~spec
        ~name:"tx"
        ~push_when_popping:true
        ~push:(i.tx_push |: i.br_in_valid)
        ~pop:load
        ~din:tx_din
    in
    let rx_push = push &: ~:bridged in
    let rx_empty, rx_full, rx_head, rx_n =
      Ch.fifo ~spec ~name:"rx" ~push_when_popping:false ~push:rx_push ~pop:i.rx_pop ~din:sh
    in
    let shifted = mux2 msb (concat_msb [ sh.:[6, 0]; inb ]) (concat_msb [ inb; sh.:[7, 1] ]) in
    let sh_next = mux2 (load &: ~:tx_empty) tx_head (mux2 shift shifted sh) in
    sh <== (reg spec ~enable:vdd sh_next -- "shreg");
    let br_out_valid = push &: bridged in
    let drop = ((rx_push &: rx_full) |: (br_out_valid &: ~:(i.peer_accept))) -- "drop" in
    let overrun = wire 1 in
    overrun <== (reg spec ~enable:vdd ((overrun |: drop) &: ~:(i.clr_fault)) -- "overrun_q");
    let tx_accept = ~:tx_full |: (load &: ~:tx_empty) in
    { O.endbit
    ; tx_empty
    ; tx_full
    ; rx_empty
    ; rx_full
    ; rx_head
    ; overrun
    ; cfg
    ; tx_accept
    ; br_out_valid
    ; br_out_data = sh
    ; drop
    ; tx_n
    ; rx_n
    }
  ;;

  let hierarchical ~instance scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"petrichip_channel_br" ~instance create i
  ;;
end
