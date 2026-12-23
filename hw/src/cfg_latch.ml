(* Config storage in latches (Config.latch_cfg). Hardcaml has no latch, so
   each config word is an instance of the hand-written module below (W
   transparent-high latches; the PDK latch map turns each bit into one
   sg13cmos5l_dlhq_1, which has no reset pin and so no tie cell).

   For Cyclesim, which cannot simulate instances, [model] makes each word a
   flop with enable G instead. The write scheme (regs.ml) makes the two
   equivalent: G is a one-clock pulse and D is stable for clocks on either
   side of it, so the latch and the flop end up holding the same word. *)

open! Base
open! Hardcaml
open! Signal

(* set by the test benches (hw/tb) before building a circuit *)
let model = ref false
let module_name = "petrichip_cfg_latch"

let create ~clock ~g ~d ~name =
  if !model
  then reg (Reg_spec.create ~clock ()) ~enable:g d -- name
  else (
    let w = width d in
    let o =
      Instantiation.create
        ()
        ~name:module_name
        ~instance:(name ^ "_l")
        ~parameters:[ Parameter.create ~name:"W" ~value:(Parameter.Value.Int w) ]
        ~inputs:[ "G", g; "D", d ]
        ~outputs:[ "Q", w ]
    in
    Map.find_exn o "Q" -- name)
;;

(* appended to the generated Verilog of a latch_cfg build (bin/generate.ml) *)
let verilog =
  {|
// PetriChip config store (hand-written; hw/src/cfg_latch.ml): W latches,
// transparent while G is high. G is a one-clock pulse from a flop ANDed with
// a row/word decode that is stable around it, and D is held for many clocks
// on either side, so G is glitch-free and the latches never race D. The
// engine only reads them; config is static while the net runs.
/* verilator lint_off LATCH */
module petrichip_cfg_latch #(
    parameter W = 16
) (
    input  wire         G,
    input  wire [W-1:0] D,
    output reg  [W-1:0] Q
);
  always @(G or D)
    if (G) Q = D;
endmodule
/* verilator lint_on LATCH */
|}
;;
