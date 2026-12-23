(* Cyclesim tests of petrichip_core, one per SPEC 1.3 rule, on the small
   build (Config.Small), driven only through the host SPI like the chip.
   `make hwtest` runs them. *)

open! Base
open Petrichip

let failures = ref 0

let check name cond =
  if not cond
  then (
    Int.incr failures;
    Stdio.printf "FAIL %s\n" name)
  else Stdio.printf "ok   %s\n" name
;;

let eq name got want =
  if got <> want
  then (
    Int.incr failures;
    Stdio.printf "FAIL %s: got 0x%x want 0x%x\n" name got want)
  else Stdio.printf "ok   %s\n" name
;;

module Tests (Cfg : Config.S) = struct
module T = Petrichip_tb.Tb.Make (Cfg)
open T

let test_id () =
  let t = create () in
  eq "id" (read t A.id) A.id_value;
  eq "size places" (read t A.size_places) Cfg.places;
  eq "size rows" (read t A.size_rows) Cfg.rows;
  eq "size words" (read t A.size_words) L.words;
  eq "mark after reset" (mark t) 0;
  eq "ctrl after reset" (read t A.ctrl) 0
;;

let test_readback () =
  let t = create () in
  let r = { row with inp = [ 3; 9 ]; out = [ 15 ]; pa0 = 5, E.pa_toggle; delay = 1234 } in
  load t [ 2, r ];
  write t A.row_sel [ 2 ];
  let got = read_n t A.row_data L.words in
  check "row readback" (List.equal Int.equal got (encode r));
  eq "row_sel advanced" (read t A.row_sel) 3
;;

let test_immediate () =
  let t = create () in
  load t [ 5, { row with inp = [ 0 ]; out = [ 1 ] } ];
  set_mark t 0b1;
  step t;
  eq "imm: token moved" (mark t) 0b10;
  eq "imm: fired" (read t A.fired) (1 lsl 5);
  eq "imm: fired cleared by read" (read t A.fired) 0;
  step t;
  eq "imm: nothing more" (mark t) 0b10
;;

let test_timed () =
  let t = create () in
  load t [ 1, { row with inp = [ 0 ]; out = [ 1 ]; delay = 3 } ];
  set_mark t 0b1;
  for k = 1 to 3 do
    step t;
    eq (Printf.sprintf "timed: waiting after %d" k) (mark t) 0b1
  done;
  step t;
  eq "timed: fires on DELAY+1th clock" (mark t) 0b10
;;

let test_guard_restart () =
  (* a guard that drops restarts the wait: pin 2 high for 2 clocks, low, then high *)
  let t = create () in
  load t [ 0, { row with inp = [ 0 ]; out = [ 1 ]; pg0 = 2, E.pg_high; delay = 2 } ];
  set_mark t 0b1;
  set_pins t 0b100;
  wait t 4;
  step t;
  step t;
  set_pins t 0;
  wait t 4;
  step t;
  set_pins t 0b100;
  wait t 4;
  step t;
  step t;
  eq "restart: still waiting" (mark t) 0b1;
  step t;
  eq "restart: fires after 3 fresh clocks" (mark t) 0b10
;;

let test_conflict () =
  let t = create () in
  load
    t
    [ 4, { row with inp = [ 0 ]; out = [ 1 ] }
    ; 5, { row with inp = [ 0; 2 ]; out = [ 3 ] }
    ; 6, { row with inp = [ 2 ]; out = [ 4 ] }
    ; 7, { row with inp = [ 5 ]; out = [ 6 ] }
    ];
  set_mark t 0b100101;
  step t;
  (* 4 wins place 0; 5 is blocked but still blocks 6 on place 2; 7 is free *)
  eq "conflict: lower wins, blocked still blocks" (mark t) 0b1000110
;;

let test_arcs () =
  let t = create () in
  load
    t
    [ 4, { row with inp = [ 0 ]; out = [ 1 ]; test0 = Some (7, false) }
    ; 5, { row with inp = [ 2 ]; out = [ 3 ]; test0 = Some (8, true) }
    ];
  set_mark t ((1 lsl 0) lor (1 lsl 2) lor (1 lsl 8));
  step t;
  eq "arcs: read arc blocks, inhibitor blocks" (mark t) ((1 lsl 0) lor (1 lsl 2) lor (1 lsl 8));
  set_mark t ((1 lsl 0) lor (1 lsl 2) lor (1 lsl 7));
  step t;
  eq "arcs: both pass, read token kept" (mark t) ((1 lsl 1) lor (1 lsl 3) lor (1 lsl 7))
;;

let test_pins () =
  let t = create () in
  load t [ 4, { row with inp = [ 0 ]; out = [ 1 ]; pa0 = 3, E.pa_high; pa1 = 9, E.pa_toggle } ];
  set_mark t 1;
  step t;
  eq "pins: out" (read t A.pin_out) ((1 lsl 3) lor (1 lsl 9));
  eq "pins: oe" (read t A.pin_oe) ((1 lsl 3) lor (1 lsl 9));
  eq "pins: no clash" (read t A.status land 3) 0
;;

let test_pinclash () =
  let t = create () in
  load
    t
    [ 4, { row with inp = [ 0 ]; out = [ 1 ]; pa0 = 3, E.pa_high }
    ; 5, { row with inp = [ 2 ]; out = [ 3 ]; pa0 = 3, E.pa_low }
    ];
  set_mark t 0b101;
  step t;
  eq "pinclash: lower row wins" (read t A.pin_out) (1 lsl 3);
  eq "pinclash: flag" (read t A.status land 3) 2
;;

let test_overflow () =
  let t = create () in
  load t [ 4, { row with inp = [ 0 ]; out = [ 1 ] } ];
  write t A.ctrl [ 4 ];
  (* HALT_ON_FAULT *)
  set_mark t 0b11;
  write t A.ctrl [ 5 ];
  (* RUN + HALT *)
  wait t 4;
  eq "overflow: flag, halted" (read t A.status land 7) 1;
  eq "overflow: marking" (mark t) 0b10;
  write t A.ctrl [ 8 ];
  eq "overflow: cleared" (read t A.status land 3) 0
;;

let test_latency () =
  let t = create () in
  load t [ 4, { row with inp = [ 0 ]; out = [ 1 ]; pg0 = 2, E.pg_rise; pa0 = 5, E.pa_high } ];
  set_mark t 1;
  run t;
  wait t 10;
  set_pins t 0b100;
  let n = ref 0 in
  while pins_out t land (1 lsl 5) = 0 && !n < 20 do
    cycle t;
    Int.incr n
  done;
  eq "latency pin in -> pin out (clocks)" !n 3
;;

(* SPEC 2 UART TX on channel 0, pin 6, B clocks per bit. *)
let test_uart_tx () =
  let t = create () in
  let b = 6 in
  let idle, data, stop = 0, 1, 2 in
  load
    t
    [ ( 0
      , { row with
          inp = [ idle ]
        ; out = [ data ]
        ; da = 0, E.da_load
        ; pa0 = 6, E.pa_low
        ; ca = 0, E.ca_reload
        } )
    ; ( 1
      , { row with
          inp = [ data ]
        ; out = [ data ]
        ; cg = 0, E.cg_nonzero
        ; pa0 = 6, E.pa_data
        ; da = 0, E.da_shift
        ; ca = 0, E.ca_dec
        ; delay = b - 1
        } )
    ; ( 2
      , { row with
          inp = [ data ]
        ; out = [ stop ]
        ; cg = 0, E.cg_zero
        ; pa0 = 6, E.pa_high
        ; delay = b - 1
        } )
    ; 3, { row with inp = [ stop ]; out = [ idle ]; delay = b - 1 }
    ];
  write t (A.counter 0) [ 8 ];
  write t A.pin_out [ 1 lsl 6 ];
  write t A.pin_oe [ 1 lsl 6 ];
  write t (A.chan_cfg 0) [ 0 ];
  write t (A.chan_fifo 0) [ 0xA5; 0x3C ];
  set_mark t (1 lsl idle);
  run t;
  wait t 2000;
  (* decode from the per-clock log of pin 6 *)
  let line = Array.of_list_rev_map t.log ~f:(fun v -> (v lsr 6) land 1) in
  let pos = ref 0 in
  (* skip the reset period, before the host drives the line high *)
  while line.(!pos) = 0 do
    Int.incr pos
  done;
  let recv () =
    while !pos < Array.length line - 1 && line.(!pos) = 1 do
      Int.incr pos
    done;
    let at k = line.(!pos + (b / 2) + (k * b)) in
    let v = List.foldi (List.init 8 ~f:(fun k -> at (k + 1))) ~init:0 ~f:(fun k acc x -> acc lor (x lsl k)) in
    let r = at 0, v, at 9 in
    pos := !pos + (9 * b) + (b / 2);
    r
  in
  let s0, v0, p0 = recv () in
  let s1, v1, p1 = recv () in
  check "uart: start bits low" (s0 = 0 && s1 = 0);
  eq "uart: byte 0" v0 0xA5;
  eq "uart: byte 1" v1 0x3C;
  check "uart: stop bits high" (p0 = 1 && p1 = 1);
  eq "uart: idle again" (mark t) (1 lsl idle);
  check "uart: tx empty" (read t (A.chan_cfg 0) land 0x100 <> 0)
;;

let test_fifo_roundtrip () =
  let t = create () in
  load
    t
    [ 4, { row with inp = [ 4 ]; out = [ 5 ]; da = 0, E.da_load }
    ; 5, { row with inp = [ 5 ]; out = [ 6 ]; da = 0, E.da_push }
    ];
  write t (A.chan_fifo 0) [ 0x3C ];
  set_mark t (1 lsl 4);
  step t;
  step t;
  eq "fifo: marking" (mark t) (1 lsl 6);
  eq "fifo: rx word" (read t (A.chan_fifo 0)) 0x3C;
  eq "fifo: rx empty after pop" (read t (A.chan_fifo 0)) 0
;;

let test_counter_guard_and_load_guard () =
  let t = create () in
  (* LOAD row with empty TX FIFO is not enabled *)
  load t [ 4, { row with inp = [ 0 ]; out = [ 1 ]; da = 0, E.da_load } ];
  set_mark t 1;
  step t;
  eq "load guard: empty fifo blocks" (mark t) 1;
  load
    t
    [ 4, { row with inp = [ 0 ]; out = [ 0 ]; cg = 1, E.cg_nonzero; ca = 1, E.ca_dec }
    ; 5, { row with inp = [ 0 ]; out = [ 2 ]; cg = 1, E.cg_zero }
    ];
  write t (A.counter 1) [ 3 ];
  load
    t
    [ 3, { row with inp = [ 3 ]; out = [ 0 ]; ca = 1, E.ca_reload }
    ; 4, { row with inp = [ 0 ]; out = [ 0 ]; cg = 1, E.cg_nonzero; ca = 1, E.ca_dec }
    ; 5, { row with inp = [ 0 ]; out = [ 2 ]; cg = 1, E.cg_zero }
    ];
  set_mark t (1 lsl 3);
  for _ = 1 to 5 do
    step t
  done;
  eq "counter: reload, 3 decs, exit at zero" (mark t) (1 lsl 2);
  eq "counter: value" (read t (A.counter 1)) 0
;;

let all () =
  test_id ();
  test_readback ();
  test_immediate ();
  test_timed ();
  test_guard_restart ();
  test_conflict ();
  test_arcs ();
  test_pins ();
  test_pinclash ();
  test_overflow ();
  test_latency ();
  test_uart_tx ();
  test_fifo_roundtrip ();
  test_counter_guard_and_load_guard ()
;;
end

module Flop = Tests (Config.Small)
module Latch = Tests (Config.Latch (Config.Small))

let () =
  Stdio.printf "== small (flop config)\n";
  Flop.all ();
  Stdio.printf "== small-latch (latch config)\n";
  Latch.all ();
  (* the default build elaborates *)
  (let scope = Hardcaml.Scope.create ~flatten_design:true () in
   let module C =
     Hardcaml.Circuit.With_interface (Petrichip_core.I) (Petrichip_core.O)
   in
   ignore (C.create_exn ~name:"petrichip_core" (Petrichip_core.create scope)));
  Stdio.printf "default build elaborates\n";
  if !failures > 0
  then (
    Stdio.printf "%d FAILURES\n" !failures;
    Stdlib.exit 1)
  else Stdio.printf "test_core: all ok\n"
;;
