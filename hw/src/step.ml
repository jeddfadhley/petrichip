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

  let create _scope (i : _ I.t) =
    let p = C.places in
    let rows = List.zip_exn (List.zip_exn (Util.bits_lsb i.ready) i.inm) i.outm in
    let _, fires, dups, cons, prod =
      List.fold
        rows
        ~init:(zero p, [], [], zero p, zero p)
        ~f:(fun (racc, fires, dups, cons, prod) ((rdy, inm), outm) ->
          let blocked = (inm &: racc) <>:. 0 in
          let fire = i.adv &: (rdy &: ~:blocked) in
          let racc = racc |: (inm &: Util.rep rdy p) in
          let o = outm &: Util.rep fire p in
          (* a second firing row producing into the same place *)
          let dup = (o &: prod) <>:. 0 in
          racc, fire :: fires, dup :: dups, cons |: (inm &: Util.rep fire p), prod |: o)
    in
    let fire = concat_lsb (List.rev fires) -- "fire" in
    let held = i.marking &: ~:cons in
    (* lean (SPEC 1.3b): the two-producer check is not built *)
    let overflow =
      if C.lean
      then (prod &: held) <>:. 0
      else ((prod &: held) <>:. 0) |: reduce ~f:( |: ) dups
    in
    { O.fire; consumed = cons; produced = prod; overflow }
  ;;

  let hierarchical scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"petrichip_step" create i
  ;;
end
