(* PetriChip sizes. Every block is built from these numbers, so a different
   chip (the 4x2 version, a bigger 8x4) is one edit to [Default] plus
   `make verilog`. Limits: places <= 256, rows <= 255, 1 <= timed <= rows,
   counters <= 16, channels <= 4, fifo_depth a power of two >= 2. *)

module type S = sig
  val places : int (* P: 1-bit places *)
  val rows : int (* R: transitions *)
  val timed : int (* T: rows 0..T-1 have a 16-bit DELAY *)
  val counters : int (* C: 8-bit counters, each with a reload register *)
  val channels : int (* K: 8-bit shift register + TX FIFO + RX FIFO *)
  val fifo_depth : int (* D: entries per FIFO *)
  val row_readback : bool (* ROW_DATA readable over SPI (costs a big mux) *)

  val lean : bool
  (* SPEC 1.3b: pins take the OR of every acting slot's code instead of the
     lowest slot's action, and two producers into one place are not flagged.
     Identical to the full chip on every net pncheck accepts. *)

  val latch_cfg : bool
  (* Row config (rows and DELAYs) in latches instead of flops (cfg_latch.ml):
     about 36 um2 less per bit (notes/AREA.md, notes/FIT.md). Same
     behaviour; the host interface is unchanged. *)

  (* SPEC 1.5 features. All false in the SPEC 1.3 presets, which are then
     unchanged. *)
  val bridge : bool (* D_CFG bit 5: channel k's PUSH writes channel k^1's TX FIFO *)
  val fault_capture : bool (* FAULT_INFO: kind and place / pin / channel of the first fault *)
  val breakpoint : bool (* BP_PLACE / BP_ROW: RUN clears on a hit, STATUS bit 3 *)
  val ctr_inc : bool (* CA mode 3 = INC (else no action) *)
  val start_high : bool (* pins_in[15] high through reset: pins 8-14 start high *)
end

module No_features = struct
  let bridge = false
  let fault_capture = false
  let breakpoint = false
  let ctr_inc = false
  let start_high = false
end

(* The build that `make verilog` emits. SPEC.md 1.1 sizes until lane G
   settles notes/AREA.md. *)
module Default : S = struct
  let places = 32
  let rows = 48
  let timed = 32
  let counters = 4
  let channels = 2
  let fifo_depth = 8
  let row_readback = false
  let lean = false
  let latch_cfg = false

  include No_features
end

(* Small build used by the fast Cyclesim tests. *)
module Small : S = struct
  let places = 16
  let rows = 8
  let timed = 4
  let counters = 2
  let channels = 1
  let fifo_depth = 4
  let row_readback = true
  let lean = false
  let latch_cfg = false

  include No_features
end

(* Named size presets for `generate.exe -config NAME` (CI builds one GDS per
   preset under ci/configs/NAME). [Spec] equals [Default]. *)
module Spec : S = Default

module Mid : S = struct
  let places = 48
  let rows = 64
  let timed = 32
  let counters = 8
  let channels = 4
  let fifo_depth = 8
  let row_readback = false
  let lean = false
  let latch_cfg = false

  include No_features
end

module Big : S = struct
  let places = 64
  let rows = 64
  let timed = 48
  let counters = 8
  let channels = 4
  let fifo_depth = 8
  let row_readback = false
  let lean = false
  let latch_cfg = false

  include No_features
end

(* The lean variant of a preset: same sizes, SPEC 1.3b rules. *)
module Lean (X : S) : S = struct
  include X

  let lean = true
end

(* The latch-config variant of a preset. *)
module Latch (X : S) : S = struct
  include X

  let latch_cfg = true
end

(* Presets sized to fit the 8x4 core with latch config and the lean pin rule
   (notes/AREA.md ladder, notes/FIT.md): default P32 R44 T28, stretch at the
   SPEC sizes, safe P32 R40 T24. *)
module Fit_default : S = struct
  let places = 32
  let rows = 44
  let timed = 28
  let counters = 4
  let channels = 2
  let fifo_depth = 8
  let row_readback = false
  let lean = true
  let latch_cfg = true

  include No_features
end

module Fit_stretch : S = Latch (Lean (Spec))

module Fit_safe : S = struct
  include Fit_default

  let rows = 40
  let timed = 24
end

(* SPEC 1.5: Fit_default's sizes (P32 R44 T28, latch config), 8 counters,
   4 channels with 4-deep FIFOs, every feature on; full pin rules (feat-lean
   is the one to harden). Must equal sw/petri/config.py FEAT. *)
module Feat : S = struct
  include Fit_default

  let lean = false
  let counters = 8
  let channels = 4
  let fifo_depth = 4
  let bridge = true
  let fault_capture = true
  let breakpoint = true
  let ctr_inc = true
  let start_high = true
end

(* Small build with every feature (sw/petri/config.py SMALL_FEAT), for the
   random cosim. *)
module Small_feat : S = struct
  include Small

  let counters = 4
  let channels = 2
  let bridge = true
  let fault_capture = true
  let breakpoint = true
  let ctr_inc = true
  let start_high = true
end

module Spec_lean = Lean (Spec)
module Mid_lean = Lean (Mid)
module Big_lean = Lean (Big)
module Small_lean = Lean (Small)
module Feat_lean = Lean (Feat)

(* feat-lean on Fit_safe's sizes (P32 R40 T24): the fallback if feat-lean
   (about fit-stretch's area) does not route. sw/petri/config.py FEAT_SAFE. *)
module Feat_safe : S = struct
  include Feat_lean

  let rows = 40
  let timed = 24
end
module Small_feat_lean = Lean (Small_feat)

(* THE SHIPPED CHIP: src/petrichip_core.v. One edit here (and DEFAULT in
   sw/petri/config.py), then `make verilog`. *)
module Ship : S = Feat_safe

let presets : (string * (module S)) list =
  [ "default", (module Ship)
  ; "spec", (module Spec)
  ; "mid", (module Mid)
  ; "big", (module Big)
  ; "small", (module Small)
  ; "spec-lean", (module Spec_lean)
  ; "mid-lean", (module Mid_lean)
  ; "big-lean", (module Big_lean)
  ; "small-lean", (module Small_lean)
  ; "small-latch", (module Latch (Small))
  ; "small-lean-latch", (module Latch (Small_lean))
  ; "fit-default", (module Fit_default)
  ; "fit-stretch", (module Fit_stretch)
  ; "fit-safe", (module Fit_safe)
  ; "feat", (module Feat)
  ; "feat-lean", (module Feat_lean)
  ; "feat-safe", (module Feat_safe)
  ; "small-feat", (module Small_feat)
  ; "small-feat-lean", (module Small_feat_lean)
  ]
;;
