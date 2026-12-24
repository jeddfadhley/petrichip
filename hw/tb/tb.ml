(* Cyclesim bench for petrichip_core: SPI host bit-bang (Chronium's wire
   format, SCK = clk/8, same timing as sw/petri_host.py), row encoder from
   Layout, and helpers. *)

open! Base
open Hardcaml
open Petrichip

module Make (Cfg : Config.S) = struct
  module Core = Petrichip_core.Make (Cfg)
  module L = Layout.Make (Cfg)
  module A = L.Addr
  module E = Layout.Enc
  module Sim = Cyclesim.With_interface (Petrichip_core.I) (Petrichip_core.O)

  type t =
    { sim : Sim.t
    ; i : Bits.t ref Petrichip_core.I.t
    ; o : Bits.t ref Petrichip_core.O.t
    ; mutable cycles : int
    ; mutable log : int list (* pins_out after each clock, newest first *)
    ; mutable on_cycle : unit -> unit (* called after every clock *)
    }

  let set1 r v = r := Bits.of_int ~width:1 v

  let cycle t =
    Cyclesim.cycle t.sim;
    t.cycles <- t.cycles + 1;
    t.log <- Bits.to_int !(t.o.pins_out) :: t.log;
    t.on_cycle ()
  ;;

  let wait t n =
    for _ = 1 to n do
      cycle t
    done
  ;;

  let set_pins t v = t.i.pins_in := Bits.of_int ~width:16 v
  let pins_out t = Bits.to_int !(t.o.pins_out)
  let pins_oe t = Bits.to_int !(t.o.pins_oe)

  let create ?config ?(pins = 0) () =
    (* Cyclesim cannot run the config latch instances: use their model *)
    Cfg_latch.model := true;
    let scope = Scope.create ~flatten_design:true () in
    let sim = Sim.create ?config (Core.create scope) in
    let t = { sim; i = Cyclesim.inputs sim; o = Cyclesim.outputs sim; cycles = 0; log = []; on_cycle = (fun () -> ()) } in
    set1 t.i.rst_n 0;
    set1 t.i.spi_cs_n 1;
    set1 t.i.spi_sck 0;
    set1 t.i.spi_mosi 0;
    set_pins t pins;
    wait t 4;
    set1 t.i.rst_n 1;
    wait t 4;
    t
  ;;

  let half = 4

  let transfer t bytes =
    set1 t.i.spi_cs_n 0;
    wait t half;
    let rx =
      List.map bytes ~f:(fun byte ->
        let r = ref 0 in
        for b = 7 downto 0 do
          set1 t.i.spi_mosi ((byte lsr b) land 1);
          set1 t.i.spi_sck 0;
          wait t half;
          set1 t.i.spi_sck 1;
          wait t 1;
          r := (!r lsl 1) lor Bits.to_int !(t.o.spi_miso);
          wait t (half - 1)
        done;
        !r)
    in
    set1 t.i.spi_sck 0;
    wait t half;
    set1 t.i.spi_cs_n 1;
    wait t half;
    rx
  ;;

  let write t addr words =
    ignore
      (transfer
         t
         ((addr land 0x7f)
          :: List.concat_map words ~f:(fun w -> [ (w lsr 8) land 0xff; w land 0xff ]))
       : int list)
  ;;

  let read_n t addr n =
    let rx = transfer t ((0x80 lor addr) :: List.init (2 * n) ~f:(fun _ -> 0)) in
    let a = Array.of_list rx in
    List.init n ~f:(fun j -> (a.((2 * j) + 1) lsl 8) lor a.((2 * j) + 2))
  ;;

  let read t addr = List.hd_exn (read_n t addr 1)

  (* A row, in assembler terms. *)
  type row =
    { inp : int list
    ; out : int list
    ; test0 : (int * bool) option (* place, inhibitor? *)
    ; test1 : (int * bool) option
    ; pg0 : int * int (* pin, mode *)
    ; pg1 : int * int
    ; cg : int * int (* counter, mode *)
    ; dg : int
    ; pa0 : int * int
    ; pa1 : int * int
    ; ca : int * int
    ; da : int * int (* channel, mode *)
    ; delay : int
    }

  let row =
    { inp = []
    ; out = []
    ; test0 = None
    ; test1 = None
    ; pg0 = 0, 0
    ; pg1 = 0, 0
    ; cg = 0, 0
    ; dg = 0
    ; pa0 = 0, 0
    ; pa1 = 0, 0
    ; ca = 0, 0
    ; da = 0, 0
    ; delay = 0
    }
  ;;

  let set_of l = List.fold l ~init:0 ~f:(fun acc p -> acc lor (1 lsl p))

  let encode r =
    let bits = Array.create ~len:L.cfg_bits false in
    let put (off, w) v =
      for j = 0 to w - 1 do
        bits.(off + j) <- (v lsr j) land 1 = 1
      done
    in
    let put_set (off, _) l = List.iter l ~f:(fun p -> bits.(off + p) <- true) in
    put_set L.f_in r.inp;
    put_set L.f_out r.out;
    let test = function
      | None -> 0
      | Some (p, inh) -> p lor (1 lsl L.pb) lor ((if inh then 1 else 0) lsl (L.pb + 1))
    in
    put L.f_test0 (test r.test0);
    put L.f_test1 (test r.test1);
    let pm (p, m) = p lor (m lsl 4) in
    put L.f_pg0 (pm r.pg0);
    put L.f_pg1 (pm r.pg1);
    put L.f_cg (fst r.cg lor (snd r.cg lsl L.cb));
    put L.f_dg r.dg;
    put L.f_pa0 (pm r.pa0);
    put L.f_pa1 (pm r.pa1);
    put L.f_ca (fst r.ca lor (snd r.ca lsl L.cb));
    put L.f_da (fst r.da lor (snd r.da lsl L.kb));
    List.init L.nd_words ~f:(fun w ->
      List.fold (List.init 16 ~f:Fn.id) ~init:0 ~f:(fun acc j ->
        let b = (16 * w) + j in
        if b < L.cfg_bits && bits.(b) then acc lor (1 lsl j) else acc))
    @ [ r.delay ]
  ;;

  (* Load a full program: [rows] is (index, row) list, other rows zero. *)
  let load t rows =
    let all =
      List.init Cfg.rows ~f:(fun k ->
        match List.Assoc.find rows ~equal:Int.equal k with
        | Some r -> r
        | None -> row)
    in
    write t A.row_sel [ 0 ];
    write t A.row_data (List.concat_map all ~f:encode)
  ;;

  (* value of a named internal register (needs ~config:Cyclesim.Config.trace_all) *)
  let peek t name =
    match Cyclesim.lookup_reg_by_name t.sim name with
    | Some r -> Cyclesim.Reg.to_int r
    | None ->
      (match Cyclesim.lookup_node_by_name t.sim name with
       | Some n -> Bits.to_int (Cyclesim.Node.to_bits n)
       | None -> failwith ("Tb.peek: no signal " ^ name))
  ;;

  let mark t = read_n t A.mark L.place_words |> List.foldi ~init:0 ~f:(fun w acc v -> acc lor (v lsl (16 * w)))

  let set_mark t m =
    write t A.mark (List.init L.place_words ~f:(fun w -> (m lsr (16 * w)) land 0xffff))
  ;;

  let step t = write t A.ctrl [ 2 ]
  let run t = write t A.ctrl [ 1 ]
  let stop t = write t A.ctrl [ 0 ]
end
