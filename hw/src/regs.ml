(* Row program store: ROW_SEL / ROW_DATA. Writing ROW_SEL picks a row and
   restarts at word 0; each ROW_DATA word goes to (row, word) and advances,
   moving to the next row after the DELAY word. Only the used bits are
   stored, with no reset (the host loads every row; SPEC 1.4 "reset clears
   RUN and the marking"): flops, or latches with Config.latch_cfg. *)

open! Base
open! Hardcaml
open! Signal

module Make (C : Config.S) = struct
  module L = Layout.Make (C)

  module I = struct
    type 'a t =
      { clk : 'a
      ; clear : 'a
      ; wr : 'a
      ; rd_done : 'a
      ; addr : 'a [@bits 7]
      ; data : 'a [@bits 16]
      }
    [@@deriving hardcaml]
  end

  module O = struct
    type 'a t =
      { cfg : 'a list [@length C.rows] [@bits L.cfg_bits]
      ; delay : 'a list [@length C.timed] [@bits 16]
      ; rowsel : 'a [@bits 8]
      ; rdata : 'a [@bits 16]
      }
    [@@deriving hardcaml]
  end

  let create _scope (i : _ I.t) =
    let spec = Reg_spec.create ~clock:i.clk ~reset:i.clear () in
    let spec_nc = Reg_spec.create ~clock:i.clk () in
    let we_sel = i.wr &: (i.addr ==:. L.Addr.row_sel) in
    let we_data = i.wr &: (i.addr ==:. L.Addr.row_data) in
    (* a completed ROW_DATA read advances the same pointer (readback stream) *)
    let adv_ptr = (i.wr |: i.rd_done) &: (i.addr ==:. L.Addr.row_data) in
    let rowsel = wire 8
    and wsel = wire L.wsel_bits in
    let last = wsel ==:. L.words - 1 in
    rowsel
    <== (reg
           spec
           ~enable:(we_sel |: (adv_ptr &: last))
           (mux2 we_sel i.data.:[7, 0] (rowsel +:. 1))
         -- "rowsel");
    wsel
    <== (reg
           spec
           ~enable:(we_sel |: adv_ptr)
           (mux2 (we_sel |: last) (zero L.wsel_bits) (wsel +:. 1))
         -- "wsel");
    (* [store r w bw name]: the config word (row r, word w), bw bits *)
    let store =
      if C.latch_cfg
      then (
        (* Latch config (cfg_latch.ml). A ROW_DATA write is captured (data,
           target row and word) at the write edge; one clock later [pulse]
           is high for one clock and opens the target word's latches. Only
           [pulse] changes while it is high (the decode inputs settled a
           clock before), so each latch enable is glitch-free; the next
           write is at least 16 SPI clocks away, so D is stable around the
           pulse. *)
        let wdata = reg spec ~enable:we_data i.data -- "cfg_wdata" in
        let trow = reg spec ~enable:we_data rowsel -- "cfg_trow" in
        let tword = reg spec ~enable:we_data wsel -- "cfg_tword" in
        let arm = reg spec we_data -- "cfg_arm" in
        let pulse = reg spec arm -- "cfg_pulse" in
        let row_en = Array.init C.rows ~f:(fun r -> pulse &: (trow ==:. r)) in
        let word_hit = Array.init L.words ~f:(fun w -> tword ==:. w) in
        fun r w bw name ->
          Cfg_latch.create
            ~clock:i.clk
            ~g:(row_en.(r) &: word_hit.(w))
            ~d:wdata.:[bw - 1, 0]
            ~name)
      else (
        (* flops with no reset (the host loads every row) *)
        let word_we r w = we_data &: ((rowsel ==:. r) &: (wsel ==:. w)) in
        fun r w bw name -> reg spec_nc ~enable:(word_we r w) i.data.:[bw - 1, 0] -- name)
    in
    let row_words r =
      List.init L.nd_words ~f:(fun w ->
        let bw = Int.min 16 (L.cfg_bits - (16 * w)) in
        store r w bw (Printf.sprintf "row%d_w%d" r w))
    in
    let words = List.init C.rows ~f:row_words in
    let cfg = List.map words ~f:concat_lsb in
    let delay =
      List.init C.timed ~f:(fun r -> store r L.delay_word 16 (Printf.sprintf "row%d_delay" r))
    in
    let rdata =
      if C.row_readback
      then (
        let row_list r =
          let ws = List.map (List.nth_exn words r) ~f:(fun w -> Util.uext w 16) in
          let d = if r < C.timed then List.nth_exn delay r else zero 16 in
          ws @ [ d ]
        in
        let per_row = List.init C.rows ~f:(fun r -> Util.mux_pad wsel (row_list r) ~default:(zero 16)) in
        Util.mux_pad rowsel per_row ~default:(zero 16))
      else zero 16
    in
    { O.cfg; delay; rowsel; rdata }
  ;;

  let hierarchical scope i =
    let module H = Hierarchy.In_scope (I) (O) in
    H.hierarchical ~scope ~name:"petrichip_regs" create i
  ;;
end
