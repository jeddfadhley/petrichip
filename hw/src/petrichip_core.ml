(* PetriChip core: the timed Petri net engine (SPEC 1.3) behind the host SPI
   (SPEC 1.4). The port list is fixed: it must match src/tt_um_petrichip.v.
   Sizes come from a Config (config.ml); [create] builds Config.Default.

   Engine clock: [adv] = RUN, or one clock after a STEP write. On an engine
   clock rows evaluate, ready unblocked rows fire, and the marking, ages,
   pins, counters and channels update together at the clock edge. Pins are
   sampled every clock (two-flop synchroniser + one more flop for edges). *)

open! Base
open! Hardcaml
open! Signal

let num_pins = 16

module I = struct
  type 'a t =
    { clk : 'a
    ; rst_n : 'a
    ; spi_sck : 'a
    ; spi_cs_n : 'a
    ; spi_mosi : 'a
    ; pins_in : 'a [@bits num_pins]
    }
  [@@deriving hardcaml]
end

module O = struct
  type 'a t =
    { spi_miso : 'a
    ; pins_out : 'a [@bits num_pins]
    ; pins_oe : 'a [@bits num_pins]
    }
  [@@deriving hardcaml]
end

module Make (C : Config.S) = struct
  module L = Layout.Make (C)
  module A = L.Addr
  module Row = Row.Make (C)
  module Step = Step.Make (C)
  module Pins = Pins.Make (C)
  module Channel = Channel.Make (C)
  module Channel_br = Channel_br.Make (C)
  module Regs = Regs.Make (C)
  module Debug = Debug.Make (C)

  let create scope (i : _ I.t) : _ O.t =
    let clk = i.clk in
    (* rst_n: a two-flop synchroniser (asynchronous assert, synchronous
       release), whose output is the asynchronous reset of every state flop.
       The IHP cells have only reset flops (dfrbpq): a flop with no reset
       net gets a tie-high cell on RESET_B, one per flop (notes/FIT.md). *)
    let spec_rst = Reg_spec.create ~clock:clk ~reset:~:(i.rst_n) () in
    let rst_s =
      reg spec_rst ~enable:vdd (reg spec_rst ~enable:vdd vdd -- "rst_s1") -- "rst_s2"
    in
    let clear = ~:rst_s in
    let spec = Reg_spec.create ~clock:clk ~reset:clear () in
    let r ?(enable = vdd) n d = reg spec ~enable d -- n in
    (* host *)
    let rd_data = wire 16
    and no_inc = wire 1 in
    let spi =
      Spi_host.hierarchical
        scope
        { Spi_host.I.clk
        ; clear
        ; sck = i.spi_sck
        ; cs_n = i.spi_cs_n
        ; mosi = i.spi_mosi
        ; rd_data
        ; no_inc
        }
    in
    let addr = spi.addr
    and data = spi.wr_data in
    let wr_at a = spi.wr &: (addr ==:. a) in
    let rd_done_at a = spi.rd_done &: (addr ==:. a) in
    let captured = r "rd_word" ~enable:spi.rd_load rd_data in
    (* RX FIFO not empty when the read word was latched: pop only then *)
    let rx_valid = wire 1 in
    let captured_valid = r "rd_rx_valid" ~enable:spi.rd_load rx_valid in
    let regs = Regs.hierarchical scope { Regs.I.clk; clear; wr = spi.wr; rd_done = spi.rd_done; addr; data } in
    (* pins in *)
    let s1 = r "pin_s1" i.pins_in in
    let lvl = r "pin_lvl" s1 in
    let prev = r "pin_prev" lvl in
    (* control *)
    let run = wire 1 in
    let ctrl_we = wr_at A.ctrl in
    let halt = r "halt_on_fault" ~enable:ctrl_we data.:(2) in
    let step_pending = r "step_pending" (ctrl_we &: (data.:(1) &: ~:(data.:(0)))) in
    let adv = (run |: step_pending) -- "adv" in
    let clr_fault = ctrl_we &: data.:(3) in
    let marking = wire C.places in
    (* counters *)
    let cnt = List.init C.counters ~f:(fun _ -> wire 8) in
    let reload =
      List.init C.counters ~f:(fun c ->
        r (Printf.sprintf "reload%d" c) ~enable:(wr_at (A.counter c)) data.:[7, 0])
    in
    let cnt_zero = concat_lsb (List.map cnt ~f:(fun v -> v ==:. 0)) in
    (* channels *)
    let ops = List.init C.channels ~f:(fun _ -> wire 1, wire 2) in
    let chans_plain () =
      List.mapi ops ~f:(fun k (op_valid, op_mode) ->
        Channel.hierarchical
          ~instance:(Printf.sprintf "chan%d" k)
          scope
          { Channel.I.clk
          ; clear
          ; clr_fault
          ; lvl
          ; op_valid
          ; op_mode
          ; cfg_we = wr_at (A.chan_cfg k)
          ; host_data = data
          ; tx_push = wr_at (A.chan_fifo k)
          ; rx_pop = rd_done_at (A.chan_fifo k) &: captured_valid
          })
    in
    (* SPEC 1.5 bridge: channel k^1's bridged PUSH feeds k's TX FIFO *)
    let chans_bridge () =
      let k_ = C.channels in
      let bv = List.init k_ ~f:(fun _ -> wire 1)
      and bd = List.init k_ ~f:(fun _ -> wire 8)
      and pacc = List.init k_ ~f:(fun _ -> wire 1) in
      let outs =
        List.mapi ops ~f:(fun k (op_valid, op_mode) ->
          Channel_br.hierarchical
            ~instance:(Printf.sprintf "chan%d" k)
            scope
            { Channel_br.I.clk
            ; clear
            ; clr_fault
            ; lvl
            ; op_valid
            ; op_mode
            ; cfg_we = wr_at (A.chan_cfg k)
            ; host_data = data
            ; tx_push = wr_at (A.chan_fifo k)
            ; rx_pop = rd_done_at (A.chan_fifo k) &: captured_valid
            ; peer_ok = (if k lxor 1 < k_ then vdd else gnd)
            ; peer_accept = List.nth_exn pacc k
            ; br_in_valid = List.nth_exn bv k
            ; br_in_data = List.nth_exn bd k
            })
      in
      List.iteri outs ~f:(fun k _ ->
        let j = k lxor 1 in
        if j < k_
        then (
          let o = List.nth_exn outs j in
          List.nth_exn bv k <== o.Channel_br.O.br_out_valid;
          List.nth_exn bd k <== o.br_out_data;
          List.nth_exn pacc k <== o.tx_accept)
        else (
          List.nth_exn bv k <== gnd;
          List.nth_exn bd k <== zero 8;
          List.nth_exn pacc k <== vdd));
      (* named for the cosim (hw/test/cosim_rtl.ml) *)
      List.iteri outs ~f:(fun k o ->
        ignore (o.Channel_br.O.overrun -- Printf.sprintf "chan%d_overrun" k : Signal.t);
        ignore (o.tx_n -- Printf.sprintf "chan%d_tx_n" k : Signal.t);
        ignore (o.rx_n -- Printf.sprintf "chan%d_rx_n" k : Signal.t));
      List.map outs ~f:(fun (o : _ Channel_br.O.t) ->
        { Channel.O.endbit = o.endbit
        ; tx_empty = o.tx_empty
        ; tx_full = o.tx_full
        ; rx_empty = o.rx_empty
        ; rx_full = o.rx_full
        ; rx_head = o.rx_head
        ; overrun = o.overrun
        ; cfg = o.cfg
        }),
      List.map outs ~f:(fun o -> o.drop)
    in
    (* [drops]: channel overrun events this clock, for FAULT_INFO *)
    let chans, drops =
      if C.bridge || C.fault_capture then chans_bridge () else chans_plain (), []
    in
    let endbit = concat_lsb (List.map chans ~f:(fun c -> c.Channel.O.endbit)) in
    let tx_empty = concat_lsb (List.map chans ~f:(fun c -> c.Channel.O.tx_empty)) in
    (* rows *)
    let readys =
      List.mapi regs.cfg ~f:(fun rr cfg ->
        let o =
          if rr < C.timed
          then
            Row.Timed.hierarchical
              ~instance:(Printf.sprintf "row%d" rr)
              scope
              { Row.Timed.I.clk
              ; clear
              ; adv
              ; cfg
              ; delay = List.nth_exn regs.delay rr
              ; marking
              ; lvl
              ; prev
              ; cnt_zero
              ; endbit
              ; tx_empty
              }
          else
            Row.Imm.hierarchical
              ~instance:(Printf.sprintf "row%d" rr)
              scope
              { Row.Imm.I.cfg; marking; lvl; prev; cnt_zero; endbit; tx_empty }
        in
        o.Row.Timed.O.ready)
    in
    let fld f = List.map regs.cfg ~f:(fun c -> Util.field c f) in
    let step_i =
      { Step.I.adv; ready = concat_lsb readys; marking; inm = fld L.f_in; outm = fld L.f_out }
    in
    let step, ovf_places =
      if C.fault_capture
      then (
        let o = Step.Fc.hierarchical scope step_i in
        ( { Step.O.fire = o.Step.Fc.O.fire
          ; consumed = o.consumed
          ; produced = o.produced
          ; overflow = o.overflow
          }
        , o.ovf_places ))
      else Step.hierarchical scope step_i, gnd
    in
    let fires = Util.bits_lsb step.fire in
    (* SPEC 1.5 start-high option: with pins_in[15] high through reset, pins
       8-14 start high. Two flops count the first clocks out of reset. The
       first clock writes PIN_OUT as the host would (0x7F00 or 0); the pads
       are held at the option's level through reset and one clock past that
       write, so they do not dip in between. The host cannot write this
       early: an SPI word takes over a hundred clocks. *)
    let start_load, start_hold =
      if C.start_high
      then (
        let up1 = r "start_up1" vdd in
        let up2 = r "start_up2" up1 in
        ~:up1, ~:up2)
      else gnd, gnd
    in
    let start_pins v = concat_msb [ gnd; Util.rep v 7; zero 8 ] in
    let start_level = i.pins_in.:(15) in
    (* data bit for pin DATA / OD_DATA: end bit of the row's DA channel *)
    let da = fld L.f_da in
    let dbit =
      concat_lsb
        (List.map da ~f:(fun d ->
           Util.mux_pad d.:[L.kb - 1, 0] (Util.bits_lsb endbit) ~default:gnd))
    in
    let pins_i =
      { Pins.I.clk
      ; clear
      ; fire = step.fire
      ; pa = List.map2_exn (fld L.f_pa0) (fld L.f_pa1) ~f:(fun a b -> concat_msb [ b; a ])
      ; dbit
      ; host_we_out =
          (if C.start_high then wr_at A.pin_out |: start_load else wr_at A.pin_out)
      ; host_we_oe = wr_at A.pin_oe
      ; host_data =
          (if C.start_high then mux2 start_load (start_pins start_level) data else data)
      }
    in
    let pins, clash_pins =
      if C.fault_capture
      then (
        let o = Pins.Fc.hierarchical scope pins_i in
        ( { Pins.O.pins_out = o.Pins.Fc.O.pins_out; pins_oe = o.pins_oe; clash = o.clash }
        , o.clash_pins ))
      else Pins.hierarchical scope pins_i, gnd
    in
    (* counter actions: lowest firing row naming the counter wins *)
    let ca = fld L.f_ca in
    if C.ctr_inc
    then
      (* SPEC 1.5: mode 3 = INC *)
      List.iteri (List.zip_exn cnt reload) ~f:(fun c (v, rl) ->
        let hits =
          List.map2_exn fires ca ~f:(fun f a ->
            let m = a.:[L.cb + 1, L.cb] in
            f &: ((a.:[L.cb - 1, 0] ==:. c) &: (m <>:. 0)), m)
        in
        let any, m = Util.first_hit ~default:(zero 2) hits in
        v
        <== r
              (Printf.sprintf "count%d" c)
              ~enable:any
              (mux m [ v; rl; v -:. 1; v +:. 1 ]))
    else
    List.iteri (List.zip_exn cnt reload) ~f:(fun c (v, rl) ->
      let hits =
        List.map2_exn fires ca ~f:(fun f a ->
          let m = a.:[L.cb + 1, L.cb] in
          ( f &: ((a.:[L.cb - 1, 0] ==:. c) &: ((m ==:. 1) |: (m ==:. 2)))
          , m ==:. Layout.Enc.ca_dec ))
      in
      let any, dec = Util.first_hit ~default:gnd hits in
      v <== r (Printf.sprintf "count%d" c) ~enable:any (mux2 dec (v -:. 1) rl));
    (* channel actions *)
    List.iteri ops ~f:(fun k (op_valid, op_mode) ->
      let hits =
        List.map2_exn fires da ~f:(fun f d ->
          let m = d.:[L.kb + 1, L.kb] in
          f &: ((d.:[L.kb - 1, 0] ==:. k) &: (m <>:. 0)), m)
      in
      let any, m = Util.first_hit ~default:(zero 2) hits in
      op_valid <== any;
      op_mode <== m);
    (* marking: step, then host MARK write (stopped only), TOKEN_SET/CLR *)
    let stepped = mux2 adv ((marking &: ~:(step.consumed)) |: step.produced) marking in
    let wordwise base f =
      concat_lsb (List.mapi (Util.words16 base) ~f:(fun w s -> f w s))
    in
    let after_host =
      wordwise stepped (fun w s ->
        mux2 (wr_at (A.mark + w) &: ~:adv) data.:[Signal.width s - 1, 0] s)
    in
    let tset =
      wordwise stepped (fun w s ->
        Util.rep (wr_at (A.token_set + w)) (Signal.width s) &: data.:[Signal.width s - 1, 0])
    in
    let tclr =
      wordwise stepped (fun w s ->
        Util.rep (wr_at (A.token_clr + w)) (Signal.width s) &: data.:[Signal.width s - 1, 0])
    in
    marking <== r "marking" ((after_host |: tset) &: ~:tclr);
    (* SPEC 1.5 debug: FAULT_INFO, breakpoint *)
    let dbg =
      if C.fault_capture || C.breakpoint
      then (
        Some
          (Debug.hierarchical
             scope
             { Debug.I.clk
             ; clear
             ; wr = spi.wr
             ; addr
             ; data
             ; clr_fault
             ; fire = step.fire
             ; produced = step.produced
             ; ovf = step.overflow
             ; clash = pins.clash
             ; drops = (if List.is_empty drops then zero C.channels else concat_lsb drops)
             ; ovf_places = (if C.fault_capture then ovf_places else zero C.places)
             ; clash_pins = (if C.fault_capture then clash_pins else zero 16)
             }))
      else None
    in
    (* faults *)
    let ovf = wire 1
    and clash = wire 1 in
    (* notes/QUESTIONS-A.md Q8/Q11: the engine updates first (sticky faults OR in;
       with HALT_ON_FAULT any sticky fault clears RUN), then the host write
       at the same edge (CTRL sets RUN, CLR_FAULT clears the faults) *)
    let ovf_eng = ovf |: step.overflow
    and clash_eng = clash |: pins.clash in
    ovf <== r "fault_overflow" (ovf_eng &: ~:clr_fault);
    clash <== r "fault_pinclash" (clash_eng &: ~:clr_fault);
    let run_eng = run &: ~:(halt &: (ovf_eng |: clash_eng)) in
    let run_eng =
      match dbg with
      | Some d when C.breakpoint -> run_eng &: ~:(d.Debug.O.bp_hit)
      | _ -> run_eng
    in
    run <== r "run" (mux2 ctrl_we data.:(0) run_eng);
    (* FIRED: sticky per row, bits that were read are cleared *)
    let fired = wire C.rows in
    let clr_mask =
      wordwise fired (fun w s ->
        Util.rep (rd_done_at (A.fired + w)) (Signal.width s)
        &: captured.:[Signal.width s - 1, 0])
    in
    fired <== r "fired" ((fired &: ~:clr_mask) |: step.fire);
    (* read mux *)
    let arr = Array.create ~len:128 (zero 16) in
    let set a s = arr.(a) <- Util.uext s 16 in
    let k_ i = of_int ~width:16 i in
    let per f = concat_lsb (List.map chans ~f) in
    set A.id (k_ A.id_value);
    set A.ctrl (concat_lsb [ run; gnd; halt ]);
    set
      A.status
      (concat_lsb
         [ ovf
         ; clash
         ; run
         ; (match dbg with
            | Some d when C.breakpoint -> d.Debug.O.bp_flag
            | _ -> gnd)
         ; Util.uext (per (fun c -> c.Channel.O.overrun)) 4
         ; Util.uext (per (fun c -> ~:(c.Channel.O.rx_empty))) 4
         ; Util.uext (per (fun c -> c.Channel.O.tx_full)) 4
         ]);
    set A.pin_out pins.pins_out;
    set A.pin_oe pins.pins_oe;
    set A.pin_in lvl;
    List.iteri chans ~f:(fun k c ->
      set
        (A.chan_cfg k)
        (concat_lsb
           [ c.Channel.O.cfg; zero (8 - Signal.width c.Channel.O.cfg); c.tx_empty; c.tx_full; c.rx_empty; c.rx_full; c.overrun ]);
      set (A.chan_fifo k) c.rx_head);
    set A.row_sel regs.rowsel;
    set A.row_data regs.rdata;
    set A.size_words (k_ L.words);
    set A.size_fifo (k_ C.fifo_depth);
    set A.size_places (k_ C.places);
    set A.size_rows (k_ C.rows);
    set A.size_timed (k_ C.timed);
    set A.size_ck (k_ ((C.counters * 256) + C.channels));
    List.iteri (Util.words16 marking) ~f:(fun w s -> set (A.mark + w) s);
    List.iteri (Util.words16 fired) ~f:(fun w s -> set (A.fired + w) s);
    List.iteri cnt ~f:(fun c v -> set (A.counter c) v);
    Option.iter dbg ~f:(fun d ->
      if C.fault_capture then set A.fault_info d.Debug.O.fault_info;
      if C.breakpoint
      then (
        List.iteri (Util.words16 d.bp_place) ~f:(fun w s -> set (A.bp_place + w) s);
        List.iteri (Util.words16 d.bp_row) ~f:(fun w s -> set (A.bp_row + w) s)));
    rd_data <== mux addr (Array.to_list arr);
    rx_valid
    <== reduce
          ~f:( |: )
          (List.mapi chans ~f:(fun k c -> (addr ==:. A.chan_fifo k) &: ~:(c.Channel.O.rx_empty)));
    no_inc
    <== reduce
          ~f:( |: )
          ((addr ==:. A.row_data)
           :: List.init C.channels ~f:(fun k -> addr ==:. A.chan_fifo k));
    let pads_out =
      if C.start_high
      then pins.pins_out |: start_pins (start_hold &: start_level)
      else pins.pins_out
    in
    { O.spi_miso = spi.miso; pins_out = pads_out; pins_oe = pins.pins_oe }
  ;;
end

module Default = Make (Config.Default)

let create = Default.create
