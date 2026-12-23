(* SPEC 1.3 steps 3-5: conflict (lower index wins; a blocked row still
   blocks, via one prefix-OR of ready rows per place, built as a log-depth
   parallel prefix), the maximal step, and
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
    let readys = Util.bits_lsb i.ready in
    (* claims: the IN places of every ready row; a row is blocked when a
       lower-numbered ready row claims one of its IN places. The OR over
       lower rows is an exclusive parallel prefix (log depth), the same
       value as the linear accumulation it replaces (notes/TIMING.md). *)
    let claims = List.map2_exn readys i.inm ~f:(fun rdy inm -> inm &: Util.rep rdy p) in
    let lower = Util.prefix_or_excl claims in
    let fires =
      List.map3_exn readys i.inm lower ~f:(fun rdy inm lw ->
        let blocked = (inm &: lw) <>:. 0 in
        i.adv &: (rdy &: ~:blocked))
    in
    let fire = concat_lsb fires -- "fire" in
    let cons = Util.or_tree (List.map2_exn i.inm fires ~f:(fun inm f -> inm &: Util.rep f p)) in
    let os = List.map2_exn i.outm fires ~f:(fun outm f -> outm &: Util.rep f p) in
    (* prod: places produced into; multi: produced into by two or more
       firing rows (the two-producer check, full rules only) *)
    let prod, multi = Util.any_multi os in
    let held = i.marking &: ~:cons in
    (* lean (SPEC 1.3b): the two-producer check is not built *)
    let overflow =
      if C.lean
      then (prod &: held) <>:. 0
      else ((prod &: held) <>:. 0) |: (multi <>:. 0)
    in
    let hit =
      if with_hit
      then (
        let kept = prod &: held in
        if C.lean then kept else kept |: multi)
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
