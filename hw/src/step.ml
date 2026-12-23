(* SPEC 1.3 steps 3-5: conflict (lower index wins; a blocked row still
   blocks, via one prefix-OR of ready rows per place), the maximal step, and
   the OVERFLOW test. The marking register itself lives in the top. *)

open! Base
open! Hardcaml
open! Signal

module Make (C : Config.S) = struct
  module I = struct
    type 'a t =
      { adv : 'a
      ; ready : 'a [@bits C.rows]
      ; marking : 'a [@bits C.places]
      ; inm : 'a list [@length C.rows] [@bits C.places]
      ; outm : 'a list [@length C.rows] [@bits C.places]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { fire : 'a [@bits C.rows]
      ; consumed : 'a [@bits C.places]
      ; produced : 'a [@bits C.places]
      ; overflow : 'a
      }
    [@@deriving hardcaml]
  end

  (* [hit] (SPEC 1.5 first-fault capture, built only for [Fc]): the places
     that overflow this clock: produced while marked and not consumed, or
     (full rules) produced by two firing rows. Non-zero exactly when
     [overflow] is set. *)
  let build ~with_hit (i : _ I.t) =
    let p = C.places in
    let rows = List.zip_exn (List.zip_exn (Util.bits_lsb i.ready) i.inm) i.outm in
    let _, fires, dups, cons, prod, dupv =
      List.fold
        rows
        ~init:(zero p, [], [], zero p, zero p, [])
        ~f:(fun (racc, fires, dups, cons, prod, dupv) ((rdy, inm), outm) ->
          let blocked = (inm &: racc) <>:. 0 in
          let fire = i.adv &: (rdy &: ~:blocked) in
          let racc = racc |: (inm &: Util.rep rdy p) in
          let o = outm &: Util.rep fire p in
          (* a second firing row producing into the same place *)
          let both = o &: prod in
          let dup = both <>:. 0 in
          let dupv = if with_hit && not C.lean then both :: dupv else dupv in
          racc, fire :: fires, dup :: dups, cons |: (inm &: Util.rep fire p), prod |: o, dupv)
    in
    let fire = concat_lsb (List.rev fires) -- "fire" in
    let held = i.marking &: ~:cons in
    (* lean (SPEC 1.3b): the two-producer check is not built *)
    let overflow =
      if C.lean
      then (prod &: held) <>:. 0
      else ((prod &: held) <>:. 0) |: reduce ~f:( |: ) dups
    in
    let hit =
      if with_hit
      then (
        let kept = prod &: held in
        if C.lean || List.is_empty dupv then kept else kept |: reduce ~f:( |: ) dupv)
      else gnd
    in
    { O.fire; consumed = cons; produced = prod; overflow }, hit
  ;;

  let create _scope i = fst (build ~with_hit:false i)

  let hierarchical scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"petrichip_step" create i
  ;;

  module O0 = O

  (* The step with the per-row overflow vector, for fault_capture builds. *)
  module Fc = struct
    module O = struct
      type 'a t =
        { fire : 'a [@bits C.rows]
        ; consumed : 'a [@bits C.places]
        ; produced : 'a [@bits C.places]
        ; overflow : 'a
        ; ovf_places : 'a [@bits C.places]
        }
      [@@deriving hardcaml]
    end

    let create _scope i =
      let (o : _ O0.t), hit = build ~with_hit:true i in
      { O.fire = o.fire
      ; consumed = o.consumed
      ; produced = o.produced
      ; overflow = o.overflow
      ; ovf_places = hit
      }
    ;;

    let hierarchical scope i =
      let module H = Hierarchy.In_scope (I) (O) in
      H.hierarchical ~scope ~name:"petrichip_step_fc" create i
    ;;
  end
end
