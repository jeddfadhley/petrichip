(* One transition row: enable (SPEC 1.3 step 1) and, for timed rows, the age
   counter and ready test (step 2). Timed and immediate rows are separate
   modules so each is emitted once and instantiated per row. *)

open! Base
open! Hardcaml
open! Signal

module Make (C : Config.S) = struct
  module L = Layout.Make (C)

  (* Every IN place marked (and IN non-empty: an all-zero row never fires),
     test arcs satisfied, pin / counter / data guards true, and a LOAD row
     only while its TX FIFO holds data. *)
  let enabled ~cfg ~marking ~lvl ~prev ~cnt_zero ~endbit ~tx_empty =
    let fld = Util.field cfg in
    let inm = fld L.f_in in
    let marked = (inm &: ~:marking) ==:. 0 in
    let nonempty = inm <>:. 0 in
    let marks = Util.bits_lsb marking in
    let test t =
      let t = fld t in
      let idx = t.:[L.pb - 1, 0]
      and valid = t.:(L.pb)
      and inhib = t.:(L.pb + 1) in
      let m = Util.mux_pad idx marks ~default:gnd in
      (* an out-of-range place index is never satisfied *)
      let in_range = if Int.shift_left 1 L.pb = C.places then vdd else idx <:. C.places in
      ~:valid |: (in_range &: (m ^: inhib))
    in
    let lv = Util.bits_lsb lvl
    and pv = Util.bits_lsb prev in
    let pin_guard g =
      let g = fld g in
      let pin = g.:[3, 0]
      and mode = g.:[6, 4] in
      let l = mux pin lv
      and p = mux pin pv in
      mux mode [ vdd; l; ~:l; l &: ~:p; ~:l &: p; gnd; gnd; gnd ]
    in
    let cg =
      let g = fld L.f_cg in
      let z = Util.mux_pad g.:[L.cb - 1, 0] (Util.bits_lsb cnt_zero) ~default:vdd in
      mux g.:[L.cb + 1, L.cb] [ vdd; z; ~:z; gnd ]
    in
    let da = fld L.f_da in
    let chan = da.:[L.kb - 1, 0]
    and damode = da.:[L.kb + 1, L.kb] in
    let eb = Util.mux_pad chan (Util.bits_lsb endbit) ~default:gnd in
    let te = Util.mux_pad chan (Util.bits_lsb tx_empty) ~default:vdd in
    let dgm = fld L.f_dg in
    let dg = mux dgm [ vdd; eb; ~:eb; te ] in
    let is_load = damode ==:. Layout.Enc.da_load in
    let load_ok = ~:is_load |: ~:te in
    (* a data guard or LOAD on a channel that does not exist never holds *)
    let chan_ok =
      if Int.shift_left 1 L.kb = C.channels
      then vdd
      else ((dgm ==:. 0) &: ~:is_load) |: (chan <:. C.channels)
    in
    Util.tree_reduce
      ~f:( &: )
      [ marked
      ; nonempty
      ; test L.f_test0
      ; test L.f_test1
      ; pin_guard L.f_pg0
      ; pin_guard L.f_pg1
      ; cg
      ; dg
      ; load_ok
      ; chan_ok
      ]
  ;;

  module Timed = struct
    module I = struct
      type 'a t =
        { clk : 'a
        ; clear : 'a
        ; adv : 'a
        ; cfg : 'a [@bits L.cfg_bits]
        ; delay : 'a [@bits 16]
        ; marking : 'a [@bits C.places]
        ; lvl : 'a [@bits 16]
        ; prev : 'a [@bits 16]
        ; cnt_zero : 'a [@bits C.counters]
        ; endbit : 'a [@bits C.channels]
        ; tx_empty : 'a [@bits C.channels]
        }
      [@@deriving hardcaml]
    end

    module O = struct
      type 'a t =
        { ready : 'a
        ; enabled : 'a
        }
      [@@deriving hardcaml]
    end

    (* Ready when enabled and age == DELAY. The age counts while enabled and
       below DELAY, else clears (also when ready, and if the host lowered
       DELAY below it). Ages only move on an engine clock (adv). *)
    let create _scope (i : _ I.t) =
      let spec = Reg_spec.create ~clock:i.clk ~reset:i.clear () in
      let en =
        enabled
          ~cfg:i.cfg
          ~marking:i.marking
          ~lvl:i.lvl
          ~prev:i.prev
          ~cnt_zero:i.cnt_zero
          ~endbit:i.endbit
          ~tx_empty:i.tx_empty
      in
      let age = wire 16 in
      let ready = en &: (age ==: i.delay) in
      let age_next = mux2 (en &: (age <: i.delay)) (age +:. 1) (zero 16) in
      age <== (reg spec ~enable:i.adv age_next -- "age");
      { O.ready; enabled = en }
    ;;

    let hierarchical ~instance scope i =
      let module H = Hierarchy.In_scope (I) (O) in
      H.hierarchical ~scope ~name:"petrichip_row_timed" ~instance create i
    ;;
  end

  module Imm = struct
    module I = struct
      type 'a t =
        { cfg : 'a [@bits L.cfg_bits]
        ; marking : 'a [@bits C.places]
        ; lvl : 'a [@bits 16]
        ; prev : 'a [@bits 16]
        ; cnt_zero : 'a [@bits C.counters]
        ; endbit : 'a [@bits C.channels]
        ; tx_empty : 'a [@bits C.channels]
        }
      [@@deriving hardcaml]
    end

    module O = Timed.O

    let create _scope (i : _ I.t) =
      let en =
        enabled
          ~cfg:i.cfg
          ~marking:i.marking
          ~lvl:i.lvl
          ~prev:i.prev
          ~cnt_zero:i.cnt_zero
          ~endbit:i.endbit
          ~tx_empty:i.tx_empty
      in
      { O.ready = en; enabled = en }
    ;;

    let hierarchical ~instance scope i =
      let module H = Hierarchy.In_scope (I) (O) in
      H.hierarchical ~scope ~name:"petrichip_row_imm" ~instance create i
    ;;
  end
end
