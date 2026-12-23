(* Pin actions (PA0, PA1 of every firing row) and the pin output registers.
   Per pin the first acting slot wins, in order row 0 PA0, row 0 PA1, row 1
   PA0, ...; PINCLASH when a second slot acts on the same pin (also PA1 of
   the same row). Any mode but 0 claims the pin; mode 7 then changes
   nothing. A host PIN_OUT / PIN_OE write applies first and a row action on
   the same pin overrides it (lane A model, Q8). *)

open! Base
open! Hardcaml
open! Signal

module Make (C : Config.S) = struct
  module I = struct
    type 'a t =
      { clk : 'a
      ; clear : 'a
      ; fire : 'a [@bits C.rows]
      ; pa : 'a list [@length C.rows] [@bits 14]
      ; dbit : 'a [@bits C.rows]
      ; host_we_out : 'a
      ; host_we_oe : 'a
      ; host_data : 'a [@bits 16]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { pins_out : 'a [@bits 16]
      ; pins_oe : 'a [@bits 16]
      ; clash : 'a
      }
    [@@deriving hardcaml]
  end

  let create _scope (i : _ I.t) =
    let spec = Reg_spec.create ~clock:i.clk ~clear:i.clear () in
    let out_r = wire 16
    and oe_r = wire 16 in
    let slots =
      List.map3_exn (Util.bits_lsb i.fire) i.pa (Util.bits_lsb i.dbit) ~f:(fun f pa d ->
        let slot s =
          let pin = s.:[3, 0]
          and mode = s.:[6, 4] in
          let act = f &: (mode <>:. 0) in
          pin, mode, act
        in
        slot pa.:[6, 0], slot pa.:[13, 7], d)
    in
    let per_pin p =
      let hits =
        List.concat_map slots ~f:(fun ((pin0, m0, a0), (pin1, m1, a1), d) ->
          [ a0 &: (pin0 ==:. p), concat_msb [ m0; d ]
          ; a1 &: (pin1 ==:. p), concat_msb [ m1; d ]
          ])
      in
      let clash, _ =
        List.fold hits ~init:(gnd, gnd) ~f:(fun (cl, found) (h, _) ->
          cl |: (h &: found), found |: h)
      in
      let _, pl = Util.first_hit ~default:(zero 4) hits in
      let mode = pl.:[3, 1]
      and d = pl.:(0) in
      let co = mux2 i.host_we_out i.host_data.:(p) out_r.:(p)
      and ce = mux2 i.host_we_oe i.host_data.:(p) oe_r.:(p) in
      (* none HIGH LOW TOGGLE DATA RELEASE OD_DATA (7: none) *)
      let no = mux mode [ co; vdd; gnd; ~:co; d; co; gnd; co ] in
      let ne = mux mode [ ce; vdd; vdd; vdd; vdd; gnd; ~:d; ce ] in
      no, ne, clash
    in
    let pp = List.init 16 ~f:per_pin in
    let eng_out = concat_lsb (List.map pp ~f:(fun (o, _, _) -> o)) in
    let eng_oe = concat_lsb (List.map pp ~f:(fun (_, e, _) -> e)) in
    let clash = reduce ~f:( |: ) (List.map pp ~f:(fun (_, _, c) -> c)) in
    out_r <== (reg spec ~enable:vdd eng_out -- "pin_out_q");
    oe_r <== (reg spec ~enable:vdd eng_oe -- "pin_oe_q");
    { O.pins_out = out_r; pins_oe = oe_r; clash }
  ;;

  let hierarchical scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"petrichip_pins" create i
  ;;
end
