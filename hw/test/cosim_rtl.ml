(* RTL side of the co-simulation with lane A's model (hw/test/cosim.py).
   Reads a case file (whitespace-separated ints, written by cosim.py):
     n_cycles, R*W row words, mark words, C reloads, K channel cfgs,
     pin_out, pin_oe, per channel (count, bytes...), then n_cycles+1 pin
     input values (the first is held during the SPI load).
   Loads it over SPI into the build named by the optional second argument
   (a Config.presets name, default "small"), writes RUN, and prints one line
   per engine clock from the first one on:
     pins_in pins_out pins_oe marking fired faults counter0 .. counterC-1
   (marking and fired as binary strings, so any width fits). *)

open! Base
open Hardcaml
open Petrichip
module Run (Cfg : Config.S) = struct
module T = Petrichip_tb.Tb.Make (Cfg)
open T

let peek_bin t name =
  match Cyclesim.lookup_reg_by_name t.sim name with
  | Some r -> Bits.to_string (Cyclesim.Reg.to_bits r)
  | None ->
    (match Cyclesim.lookup_node_by_name t.sim name with
     | Some n -> Bits.to_string (Cyclesim.Node.to_bits n)
     | None -> failwith ("peek_bin: no signal " ^ name))

let main path =
  let ints =
    Stdio.In_channel.read_all path
    |> String.split_on_chars ~on:[ ' '; '\n'; '\t' ]
    |> List.filter ~f:(fun s -> not (String.is_empty s))
    |> List.map ~f:Int.of_string
    |> ref
  in
  let next () =
    match !ints with
    | x :: rest ->
      ints := rest;
      x
    | [] -> failwith "case file too short"
  in
  (* explicit loop: Base's List.init calls f from the last index down *)
  let take n =
    let acc = ref [] in
    for _ = 1 to n do
      acc := next () :: !acc
    done;
    List.rev !acc
  in
  let n = next () in
  let rows = take (Cfg.rows * L.words) in
  let mark = take L.place_words in
  let reloads = take Cfg.counters in
  let cfgs = take Cfg.channels in
  let pin_out = next () in
  let pin_oe = next () in
  let tx =
    let acc = ref [] in
    for _ = 1 to Cfg.channels do
      let n = next () in
      acc := take n :: !acc
    done;
    List.rev !acc
  in
  let pins = take (n + 1) in
  let t = create ~config:Cyclesim.Config.trace_all () in
  set_pins t (List.hd_exn pins);
  wait t 4;
  write t A.row_sel [ 0 ];
  write t A.row_data rows;
  write t A.mark mark;
  List.iteri reloads ~f:(fun c v -> write t (A.counter c) [ v ]);
  List.iteri cfgs ~f:(fun k v -> write t (A.chan_cfg k) [ v ]);
  write t A.pin_out [ pin_out ];
  write t A.pin_oe [ pin_oe ];
  List.iteri tx ~f:(fun k bytes -> if not (List.is_empty bytes) then write t (A.chan_fifo k) bytes);
  let cur_pins = ref (List.hd_exn pins) in
  let started = ref false in
  let out = Buffer.create 65536 in
  t.on_cycle
  <- (fun () ->
       if !started
       then
         Buffer.add_string
           out
           (String.concat
              ~sep:" "
              ([ Int.to_string !cur_pins
               ; Int.to_string (pins_out t)
               ; Int.to_string (pins_oe t)
               ; "0b" ^ peek_bin t "marking"
               ; "0b" ^ peek_bin t "fired"
               ; Int.to_string (peek t "fault_overflow" lor (peek t "fault_pinclash" lsl 1))
               ]
               @ List.init Cfg.counters ~f:(fun c ->
                 Int.to_string (peek t (Printf.sprintf "count%d" c))))
            ^ "\n")
       else if peek t "run" = 1
       then started := true);
  run t;
  List.iter (List.tl_exn pins) ~f:(fun p ->
    cur_pins := p;
    set_pins t p;
    cycle t);
  Stdio.print_string (Buffer.contents out)
;;
end

let () =
  let argv = Sys.get_argv () in
  let name = if Array.length argv > 2 then argv.(2) else "small" in
  match List.Assoc.find Config.presets ~equal:String.equal name with
  | None -> failwith ("cosim_rtl: unknown config " ^ name)
  | Some (module P : Config.S) ->
    let module R = Run (P) in
    R.main argv.(1)
;;
