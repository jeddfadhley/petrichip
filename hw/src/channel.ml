(* One data channel: 8-bit shift register, TX FIFO (host pushes, LOAD pops)
   and RX FIFO (PUSH pushes, host pops). The end bit is bit 0 (LSB first,
   UART) or bit 7 (MSB first, SPI); SHIFT moves away from the end bit and
   fills from the configured input pin. PUSH into a full RX FIFO sets the
   sticky overrun flag (CLR_FAULT on the same clock wins); a host push into
   a full TX FIFO is dropped unless a LOAD pops on that clock. *)

open! Base
open! Hardcaml
open! Signal

module Make (C : Config.S) = struct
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
      ; cfg : 'a [@bits 5]
      }
    [@@deriving hardcaml]
  end

  let fifo ~spec ~spec_nc ~name ~push_when_popping ~push ~pop ~din =
    let d = C.fifo_depth in
    let ab = Layout.clog2 d in
    let wp = wire ab
    and rp = wire ab
    and cnt = wire (ab + 1) in
    let full = cnt ==:. d
    and empty = cnt ==:. 0 in
    let do_pop = pop &: ~:empty in
    let do_push = push &: (if push_when_popping then ~:full |: do_pop else ~:full) in
    let mem =
      List.init d ~f:(fun j ->
        reg spec_nc ~enable:(do_push &: (wp ==:. j)) din
        -- Printf.sprintf "%s_mem%d" name j)
    in
    (* named for the formal probes (formal/probes.map ch_tx_head) *)
    let head = mux2 empty (zero 8) (mux rp mem) -- (name ^ "_head") in
    wp <== (reg spec ~enable:do_push (wp +:. 1) -- (name ^ "_wp"));
    rp <== (reg spec ~enable:do_pop (rp +:. 1) -- (name ^ "_rp"));
    cnt
    <== (reg
           spec
           ~enable:(do_push ^: do_pop)
           (mux2 do_push (cnt +:. 1) (cnt -:. 1))
         -- (name ^ "_count"));
    empty, full, head
  ;;

  let create _scope (i : _ I.t) =
    let spec = Reg_spec.create ~clock:i.clk ~clear:i.clear () in
    let spec_nc = Reg_spec.create ~clock:i.clk () in
    let cfg = reg spec ~enable:i.cfg_we i.host_data.:[4, 0] -- "cfg" in
    let msb = cfg.:(4) in
    let inb = mux cfg.:[3, 0] (Util.bits_lsb i.lvl) in
    let sh = wire 8 in
    let endbit = mux2 msb sh.:(7) sh.:(0) in
    let op m = i.op_valid &: (i.op_mode ==:. m) in
    let load = op Layout.Enc.da_load
    and shift = op Layout.Enc.da_shift
    and push = op Layout.Enc.da_push in
    let tx_empty, tx_full, tx_head =
      fifo ~spec ~spec_nc ~name:"tx" ~push_when_popping:true ~push:i.tx_push ~pop:load ~din:i.host_data.:[7, 0]
    in
    let rx_empty, rx_full, rx_head =
      fifo ~spec ~spec_nc ~name:"rx" ~push_when_popping:false ~push ~pop:i.rx_pop ~din:sh
    in
    let shifted = mux2 msb (concat_msb [ sh.:[6, 0]; inb ]) (concat_msb [ inb; sh.:[7, 1] ]) in
    let sh_next =
      mux2 (load &: ~:tx_empty) tx_head (mux2 shift shifted sh)
    in
    sh <== (reg spec ~enable:vdd sh_next -- "shreg");
    let overrun = wire 1 in
    overrun
    <== (reg spec ~enable:vdd ((overrun |: (push &: rx_full)) &: ~:(i.clr_fault))
         -- "overrun_q");
    { O.endbit; tx_empty; tx_full; rx_empty; rx_full; rx_head; overrun; cfg }
  ;;

  let hierarchical ~instance scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"petrichip_channel" ~instance create i
  ;;
end
