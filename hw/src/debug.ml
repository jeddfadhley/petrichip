(* SPEC 1.5 debug registers, built only when Config.fault_capture or
   Config.breakpoint is on.

   FAULT_INFO (fault_capture): [15] valid, [14] overrun, [13] PINCLASH,
   [12] OVERFLOW, [7:0] where. Written on the first clock that raises any
   of the three while valid is 0, then held until CLR_FAULT (which wins
   over a fault on the same clock). Where is the lowest set bit of
   [ovf_places] if OVERFLOW was raised, else of [clash_pins], else of
   [drops] (channels).

   BP_PLACE / BP_ROW (breakpoint): host masks. [bp_hit] is high on a clock
   where a firing row produces into a masked place or a masked row fires;
   the top clears RUN on it. [bp_flag] is STATUS bit 3, sticky until
   CLR_FAULT. *)

open! Base
open! Hardcaml
open! Signal

module Make (C : Config.S) = struct
  module L = Layout.Make (C)
  module A = L.Addr

  module I = struct
    type 'a t =
      { clk : 'a
      ; clear : 'a
      ; wr : 'a
      ; addr : 'a [@bits 7]
      ; data : 'a [@bits 16]
      ; clr_fault : 'a
      ; fire : 'a [@bits C.rows]
      ; produced : 'a [@bits C.places]
      ; ovf : 'a
      ; clash : 'a
      ; drops : 'a [@bits C.channels]
      ; ovf_places : 'a [@bits C.places]
      ; clash_pins : 'a [@bits 16]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { fault_info : 'a [@bits 16]
      ; bp_place : 'a [@bits C.places]
      ; bp_row : 'a [@bits C.rows]
      ; bp_hit : 'a
      ; bp_flag : 'a
      }
    [@@deriving hardcaml]
  end

  (* index of the lowest set bit (0 if none), 8 bits *)
  let lowest v =
    let hits = List.mapi (Util.bits_lsb v) ~f:(fun j b -> b, of_int ~width:8 j) in
    snd (Util.first_hit ~default:(zero 8) hits)
  ;;

  let create _scope (i : _ I.t) =
    let spec = Reg_spec.create ~clock:i.clk ~reset:i.clear () in
    let fault_info =
      if C.fault_capture
      then (
        let fi = wire 16 in
        let valid = fi.:(15) in
        let drop = i.drops <>:. 0 in
        let any = i.ovf |: i.clash |: drop in
        let w = Int.max C.places 16 in
        let sel =
          mux2
            i.ovf
            (Util.uext i.ovf_places w)
            (mux2 i.clash (Util.uext i.clash_pins w) (Util.uext i.drops w))
        in
        let captured =
          concat_msb [ vdd; drop; i.clash; i.ovf; zero 4; lowest sel ]
        in
        let next =
          mux2 i.clr_fault (zero 16) (mux2 (any &: ~:valid) captured fi)
        in
        fi <== (reg spec ~enable:vdd next -- "fault_info");
        fi)
      else zero 16
    in
    let mask base n name =
      if C.breakpoint
      then
        concat_lsb
          (List.init ((n + 15) / 16) ~f:(fun w ->
             let bw = Int.min 16 (n - (16 * w)) in
             reg spec ~enable:(i.wr &: (i.addr ==:. base + w)) i.data.:[bw - 1, 0]
             -- Printf.sprintf "%s%d" name w))
      else zero n
    in
    let bp_place = mask A.bp_place C.places "bp_place"
    and bp_row = mask A.bp_row C.rows "bp_row" in
    let bp_hit, bp_flag =
      if C.breakpoint
      then (
        let hit = ((i.produced &: bp_place) <>:. 0) |: ((i.fire &: bp_row) <>:. 0) in
        let flag = wire 1 in
        flag <== (reg spec ~enable:vdd ((flag |: hit) &: ~:(i.clr_fault)) -- "bp_flag");
        hit, flag)
      else gnd, gnd
    in
    { O.fault_info; bp_place; bp_row; bp_hit; bp_flag }
  ;;

  let hierarchical scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"petrichip_debug" create i
  ;;
end
