(* Cyclesim tests of the SPEC 1.5 features on Config.Small_feat (P16 R8 T4
   C4 K2 D4, every feature on), driven only through the host SPI. One test
   per feature; the random lockstep against the model is hw/test/cosim.py
   small-feat. `make hwtest` runs them. *)

open! Base
open Petrichip
module T = Petrichip_tb.Tb.Make (Config.Small_feat)
open T

let failures = ref 0

let eq name got want =
  if got <> want
  then (
    Int.incr failures;
    Stdio.printf "FAIL %s: got 0x%x want 0x%x\n" name got want)
  else Stdio.printf "ok   %s\n" name
;;

let fi_valid = 0x8000
let fi_overflow = 0x1000
let fi_pinclash = 0x2000
let fi_overrun = 0x4000
let status_break = 8

let test_map () =
  let t = create () in
  eq "map: FAULT_INFO after FIRED" A.fault_info (A.fired + L.row_words);
  eq "map: BP_PLACE" A.bp_place (A.fault_info + 1);
  eq "map: BP_ROW" A.bp_row (A.bp_place + L.place_words);
  eq "map: fault_info 0 after reset" (read t A.fault_info) 0;
  write t A.bp_place [ 0xBEEF ];
  write t A.bp_row [ 0xA5 ];
  eq "map: bp_place readback" (read t A.bp_place) 0xBEEF;
  eq "map: bp_row readback" (read t A.bp_row) 0xA5;
  write t (A.chan_cfg 0) [ 0x3F ];
  eq "map: D_CFG keeps bit 5" (read t (A.chan_cfg 0) land 0xFF) 0x3F
;;

let test_inc () =
  let t = create () in
  load t [ 4, { row with inp = [ 0 ]; out = [ 0 ]; ca = 2, E.ca_inc } ];
  set_mark t 1;
  for _ = 1 to 5 do
    step t
  done;
  eq "inc: five steps" (read t (A.counter 2)) 5;
  write t (A.counter 2) [ 254 ];
  load
    t
    [ 3, { row with inp = [ 1 ]; out = [ 0 ]; ca = 2, E.ca_reload }
    ; 4, { row with inp = [ 0 ]; out = [ 0 ]; ca = 2, E.ca_inc }
    ];
  set_mark t 0b10;
  for _ = 1 to 3 do
    step t
  done;
  eq "inc: reload 254, inc twice wraps to 0" (read t (A.counter 2)) 0
;;

let test_bridge () =
  let t = create () in
  (* ch0 bridged: LOAD ch0, PUSH ch0 (into ch1's TX), LOAD ch1, PUSH ch1 (own RX) *)
  load
    t
    [ 4, { row with inp = [ 0 ]; out = [ 1 ]; da = 0, E.da_load }
    ; 5, { row with inp = [ 1 ]; out = [ 2 ]; da = 0, E.da_push }
    ; 6, { row with inp = [ 2 ]; out = [ 3 ]; da = 1, E.da_load }
    ; 7, { row with inp = [ 3 ]; out = [ 4 ]; da = 1, E.da_push }
    ];
  write t (A.chan_cfg 0) [ 0x20 ];
  write t (A.chan_fifo 0) [ 0x5A ];
  set_mark t 1;
  step t;
  step t;
  eq "bridge: byte in ch1 TX" (read t (A.chan_cfg 1) land 0x100) 0;
  eq "bridge: ch0 RX empty" (read t (A.chan_cfg 0) land 0x400) 0x400;
  step t;
  step t;
  eq "bridge: through ch1 to its RX" (read t (A.chan_fifo 1)) 0x5A;
  eq "bridge: no overrun, no fault" (read t A.status land 0x33) 0;
  eq "bridge: FAULT_INFO clear" (read t A.fault_info) 0;
  (* partner full: the bridged push is dropped, overrun on ch0, FAULT_INFO names row 5 *)
  write t (A.chan_fifo 1) [ 1; 2; 3; 4 ];
  eq "bridge: ch1 TX full" (read t (A.chan_cfg 1) land 0x200) 0x200;
  set_mark t 0b10;
  step t;
  eq "bridge: overrun on the source channel" (read t A.status land 0x30) 0x10;
  eq "bridge: FAULT_INFO overrun channel 0" (read t A.fault_info) (fi_valid lor fi_overrun lor 0);
  write t A.ctrl [ 8 ];
  eq "bridge: CLR_FAULT clears overrun and FAULT_INFO" (read t A.fault_info lor (read t A.status land 0x30)) 0;
  (* partner full but LOADing on the same clock: pop first, push accepted *)
  set_mark t 0b110;
  step t;
  eq "bridge: full + LOAD same clock, no overrun" (read t A.status land 0x30) 0;
  eq "bridge: ch1 still full (4 - 1 + 1)" (read t (A.chan_cfg 1) land 0x200) 0x200
;;

let test_fault_info () =
  let t = create () in
  (* row 4 produces into kept place 1: OVERFLOW at place 1 *)
  load t [ 4, { row with inp = [ 0 ]; out = [ 1 ] }; 6, { row with inp = [ 2 ]; out = [ 3 ] } ];
  set_mark t 0b11;
  step t;
  eq "fault: overflow place 1" (read t A.fault_info) (fi_valid lor fi_overflow lor 1);
  (* sticky: a pin clash afterwards does not change it *)
  load
    t
    [ 4, { row with inp = [ 0 ]; out = [ 5 ]; pa0 = 3, E.pa_high }
    ; 6, { row with inp = [ 2 ]; out = [ 6 ]; pa0 = 3, E.pa_low }
    ];
  set_mark t 0b101;
  step t;
  eq "fault: sticky" (read t A.fault_info) (fi_valid lor fi_overflow lor 1);
  write t A.ctrl [ 8 ];
  eq "fault: cleared" (read t A.fault_info) 0;
  set_mark t 0b101;
  step t;
  eq "fault: pinclash pin 3" (read t A.fault_info) (fi_valid lor fi_pinclash lor 3);
  write t A.ctrl [ 8 ];
  (* two producers into one empty place (full rules): place 7 *)
  load t [ 4, { row with inp = [ 0 ]; out = [ 7 ] }; 6, { row with inp = [ 2 ]; out = [ 7 ] } ];
  set_mark t 0b101;
  step t;
  eq "fault: two producers, place 7" (read t A.fault_info) (fi_valid lor fi_overflow lor 7)
;;

let test_breakpoint () =
  let t = create () in
  (* a ring 0 -> 1 -> 2 -> 0, each hop after 3 clocks; break when place 2 is produced *)
  load
    t
    [ 0, { row with inp = [ 0 ]; out = [ 1 ]; delay = 2 }
    ; 1, { row with inp = [ 1 ]; out = [ 2 ]; delay = 2 }
    ; 2, { row with inp = [ 2 ]; out = [ 0 ]; delay = 2 }
    ];
  write t A.bp_place [ 1 lsl 2 ];
  set_mark t 1;
  run t;
  wait t 40;
  eq "bp: halted with the token on place 2" (mark t) 0b100;
  eq "bp: RUN clear, BREAK set" (read t A.status land 0xC) status_break;
  eq "bp: FIRED shows row 1" (read t A.fired) 0b11;
  (* STEP goes on one clock at a time *)
  for _ = 1 to 3 do
    step t
  done;
  eq "bp: three STEPs move the token on" (mark t) 0b001;
  (* resume with RUN + CLR_FAULT; breaks again a lap later *)
  write t A.ctrl [ 9 ];
  wait t 40;
  eq "bp: second hit" (mark t) 0b100;
  eq "bp: halted again" (read t A.status land 0xC) status_break;
  (* row breakpoint: row 2 fires (token to place 0) *)
  write t A.bp_place [ 0 ];
  write t A.bp_row [ 1 lsl 2 ];
  write t A.ctrl [ 9 ];
  wait t 40;
  eq "bp: row 2 hit" (mark t) 0b001;
  (* TOKEN_SET into a masked place does not break *)
  write t A.bp_row [ 0 ];
  write t A.bp_place [ 1 lsl 9 ];
  write t A.ctrl [ 9 ];
  write t A.token_set [ 1 lsl 9 ];
  eq "bp: TOKEN_SET does not break" (read t A.status land 0xC) 4
;;

(* start-high option: pins_in[15] through reset sets where pins 8-14 start *)
let test_start_high () =
  List.iter [ 0x8000, 0x7f00; 0xffff, 0x7f00; 0, 0; 0x7fff, 0 ] ~f:(fun (pins, want) ->
    let n s = Printf.sprintf "start %04x: %s" pins s in
    let t = create ~pins () in
    (* every clock from the first one in reset: no dip, no glitch *)
    eq (n "same level on every clock") (Bool.to_int (List.for_all t.log ~f:(Int.equal want))) 1;
    set_pins t (pins lxor 0x8000);
    wait t 20;
    eq (n "input 15 no longer matters") (pins_out t) want;
    eq (n "PIN_OUT") (read t A.pin_out) want;
    eq (n "PIN_OE") (read t A.pin_oe) 0;
    write t A.pin_out [ 0x2a00 ];
    eq (n "host write replaces it") (pins_out t) 0x2a00)
;;

let () =
  test_start_high ();
  test_map ();
  test_inc ();
  test_bridge ();
  test_fault_info ();
  test_breakpoint ();
  if !failures > 0
  then (
    Stdio.printf "%d FAILURES\n" !failures;
    Stdlib.exit 1)
  else Stdio.printf "test_features: all ok\n"
;;
