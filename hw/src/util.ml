(* Small signal helpers, kept in one place so API differences between
   Hardcaml releases are fixed here only. *)

open! Base
open! Hardcaml
open! Signal

let bit s i = s.:(i)
let field s (off, w) = s.:[off + w - 1, off]
let bits_lsb s = List.init (width s) ~f:(fun i -> s.:(i))
let rep b n = mux2 b (ones n) (zero n)

let uext s w =
  let n = width s in
  if n = w then s else if n > w then s.:[w - 1, 0] else concat_msb [ zero (w - n); s ]
;;

(* [mux] that pads a short list with [default], so an out-of-range index
   reads [default] (the last element would otherwise repeat). *)
let mux_pad idx lst ~default =
  let n = List.length lst
  and cap = Int.shift_left 1 (width idx) in
  if n >= cap
  then mux idx (List.take lst cap)
  else mux idx (lst @ List.init (cap - n) ~f:(fun _ -> default))
;;

(* Lowest-index-wins selection: [(valid, payload)] list in priority order.
   Returns (any valid, payload of the first valid or [default]). *)
let first_hit ~default hits =
  let any = reduce ~f:( |: ) (List.map hits ~f:fst) in
  let v = List.fold_right hits ~init:default ~f:(fun (h, p) acc -> mux2 h p acc) in
  any, v
;;

(* Split a vector into 16-bit words (last may be narrower) and back. *)
let words16 s =
  let w = width s in
  List.init ((w + 15) / 16) ~f:(fun j -> s.:[Int.min w ((16 * j) + 16) - 1, 16 * j])
;;
