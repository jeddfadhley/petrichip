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
(* Balanced reduction (log depth): Hardcaml's [reduce] is a left fold, a
   linear chain that synthesis with SYNTH_STRATEGY AREA keeps (notes/TIMING.md). *)
let rec tree_reduce ~f = function
  | [] -> failwith "Util.tree_reduce: empty list"
  | [ x ] -> x
  | l ->
    let rec pairs = function
      | a :: b :: t -> f a b :: pairs t
      | t -> t
    in
    tree_reduce ~f (pairs l)
;;

let or_tree l = tree_reduce ~f:( |: ) l

(* Lowest-index-wins selection as a balanced tree: (h1, p1) before (h2, p2)
   combine to (h1 | h2, h1 ? p1 : p2). Same result as the linear priority
   chain, log depth. *)
let first_hit ~default hits =
  match hits with
  | [] -> gnd, default
  | _ ->
    let any, v = tree_reduce hits ~f:(fun (h1, p1) (h2, p2) -> h1 |: h2, mux2 h1 p1 p2) in
    any, mux2 any v default
;;

(* "At least one" and "at least two" of a list of equal-width vectors, bit
   by bit, as a balanced tree: (a1, m1), (a2, m2) -> (a1 | a2, m1 | m2 | (a1 & a2)). *)
let any_multi l =
  tree_reduce
    (List.map l ~f:(fun a -> a, zero (width a)))
    ~f:(fun (a1, m1) (a2, m2) -> a1 |: a2, m1 |: m2 |: (a1 &: a2))
;;

(* Exclusive prefix OR (Brent-Kung, depth about 2 log2 n): element r is the
   OR of elements 0 .. r-1 (zero for r = 0). *)
let prefix_or_excl l =
  let rec incl = function
    | ([] | [ _ ]) as l -> l
    | l ->
      let a = Array.of_list l in
      let n = Array.length a in
      let z = Array.of_list (incl (List.init (n / 2) ~f:(fun i -> a.((2 * i)) |: a.((2 * i) + 1)))) in
      List.init n ~f:(fun j ->
        if j % 2 = 1
        then z.(j / 2)
        else if j = 0
        then a.(0)
        else z.((j / 2) - 1) |: a.(j))
  in
  match l with
  | [] -> []
  | x :: _ -> zero (width x) :: List.drop_last_exn (incl l)
;;

(* Split a vector into 16-bit words (last may be narrower) and back. *)
let words16 s =
  let w = width s in
  List.init ((w + 15) / 16) ~f:(fun j -> s.:[Int.min w ((16 * j) + 16) - 1, 16 * j])
;;
