(* Bit layout of one transition row and the SPI register map, derived from
   the sizes. `generate.exe -layout` prints all of it as JSON for the Python
   tools, so software and RTL never drift.

   A row is the fields below packed LSB first into a vector of [cfg_bits]
   bits; host word w of a row holds bits [16w, 16w+15]. The DELAY is always
   the last word ([delay_word]); immediate rows ignore it. With the SPEC 1.1
   sizes this is 119 bits in 8 words, plus DELAY = the nine words of SPEC
   1.2. *)

open! Base

let clog2 n = if n <= 1 then 1 else Int.ceil_log2 n

(* Field encodings (values of the mode sub-fields). *)
module Enc = struct
  (* TEST: idx, valid, polarity (0 = read arc, 1 = inhibitor arc) *)
  let pg_none = 0
  let pg_high = 1
  let pg_low = 2
  let pg_rise = 3
  let pg_fall = 4 (* 5..7 reserved: guard false *)
  let cg_none = 0
  let cg_zero = 1
  let cg_nonzero = 2 (* 3 reserved: guard false *)
  let dg_none = 0
  let dg_one = 1
  let dg_zero = 2
  let dg_tx_empty = 3
  let pa_none = 0
  let pa_high = 1
  let pa_low = 2
  let pa_toggle = 3
  let pa_data = 4
  let pa_release = 5
  let pa_od_data = 6 (* 7 reserved: no action *)
  let ca_none = 0
  let ca_reload = 1
  let ca_dec = 2 (* 3 reserved: no action, unless ctr_inc *)
  let ca_inc = 3 (* SPEC 1.5, with ctr_inc only *)
  let da_none = 0
  let da_load = 1
  let da_shift = 2
  let da_push = 3
end

(* Fixed extra read-only registers (not in the map of sw/petri/config.py, which ends well
   below 0x79): ID and the build sizes, so a host can check what it talks to. *)
module Id = struct
  let id = 0x7F (* R: 0x5043 *)
  let id_value = 0x5043
  let size_words = 0x7E
  let size_fifo = 0x7D
  let size_places = 0x7C
  let size_rows = 0x7B
  let size_timed = 0x7A
  let size_ck = 0x79 (* [15:8] counters, [7:0] channels *)
end

module Make (C : Config.S) = struct
  let () =
    let fail s = failwith ("PetriChip config: " ^ s) in
    if C.places < 2 || C.places > 256 then fail "places must be 2..256";
    if C.rows < 1 || C.rows > 255 then fail "rows must be 1..255";
    if C.timed < 1 || C.timed > C.rows then fail "timed must be 1..rows";
    if C.counters < 1 || C.counters > 16 then fail "counters must be 1..16";
    if C.channels < 1 || C.channels > 4 then fail "channels must be 1..4";
    if C.fifo_depth < 2 || not (Int.is_pow2 C.fifo_depth)
    then fail "fifo_depth must be a power of two >= 2"
  ;;

  let pb = clog2 C.places
  let cb = clog2 C.counters
  let kb = clog2 C.channels
  let chan_bits = 8

  (* (name, width) in packing order, LSB first *)
  let field_list =
    [ "IN", C.places
    ; "OUT", C.places
    ; "TEST0", pb + 2
    ; "TEST1", pb + 2
    ; "PG0", 7
    ; "PG1", 7
    ; "CG", cb + 2
    ; "DG", 2
    ; "PA0", 7
    ; "PA1", 7
    ; "CA", cb + 2
    ; "DA", kb + 2
    ]
  ;;

  let offsets, cfg_bits =
    let rev, total =
      List.fold field_list ~init:([], 0) ~f:(fun (acc, off) (n, w) ->
        (n, (off, w)) :: acc, off + w)
    in
    List.rev rev, total
  ;;

  let f name = List.Assoc.find_exn offsets ~equal:String.equal name
  let f_in = f "IN"
  let f_out = f "OUT"
  let f_test0 = f "TEST0"
  let f_test1 = f "TEST1"
  let f_pg0 = f "PG0"
  let f_pg1 = f "PG1"
  let f_cg = f "CG"
  let f_dg = f "DG"
  let f_pa0 = f "PA0"
  let f_pa1 = f "PA1"
  let f_ca = f "CA"
  let f_da = f "DA"
  let nd_words = (cfg_bits + 15) / 16
  let delay_word = nd_words
  let words = nd_words + 1
  let wsel_bits = clog2 words
  let place_words = (C.places + 15) / 16
  let row_words = (C.rows + 15) / 16

  (* Register map: SPEC 1.4 generalised exactly as sw/petri/config.py
     regmap(): multi-word registers on consecutive addresses (word 0 = bits
     15..0), ROW_SEL aligned up to a multiple of 8. At SPEC sizes this is
     SPEC 1.4's table. *)
  module Addr = struct
    include Id

    let ctrl = 0x01 (* RW: [0] RUN, [1] STEP (W), [2] HALT_ON_FAULT, [3] CLR_FAULT (W) *)
    let status = 0x02
    (* R: [0] OVERFLOW [1] PINCLASH [2] RUN, per channel k: [4+k] overrun,
       [8+k] RX not empty, [12+k] TX full *)
    let mark = 0x03 (* R; W ignored on an engine clock *)
    let token_set = mark + place_words
    let token_clr = token_set + place_words
    let pin_out = token_clr + place_words
    let pin_oe = pin_out + 1
    let pin_in = pin_oe + 1 (* R: synchronised pin levels *)
    let counter_base = pin_in + 1
    let counter c = counter_base + c (* W: reload. R: value *)
    let chan_base = counter_base + C.counters
    let chan_cfg k = chan_base + (2 * k)
    (* RW: [3:0] input pin, [4] MSB first. R also: [8] TX empty [9] TX full
       [10] RX empty [11] RX full [12] overrun *)
    let chan_fifo k = chan_base + (2 * k) + 1
    (* W: push to TX. R: RX head (0 if empty), popped once the word has been
       clocked out. Stream port. *)
    let row_sel = (chan_base + (2 * C.channels) + 7) / 8 * 8
    let row_data = row_sel + 1 (* stream port; reads advance too *)
    let fired = row_data + 1 (* R: sticky per row; bits read are cleared *)
    (* SPEC 1.5 feature registers, after FIRED, only when switched on *)
    let feat_base = fired + row_words
    let fault_info = feat_base (* R: [15] valid [14:12] kinds [7:0] row *)
    let bp_place = feat_base + if C.fault_capture then 1 else 0 (* RW mask *)
    let bp_row = bp_place + place_words (* RW mask *)
    let map_end = if C.breakpoint then bp_row + row_words else bp_place
  end

  (* D_CFG width: [3:0] input pin, [4] MSB first, [5] bridge (SPEC 1.5) *)
  let chan_cfg_bits = if C.bridge then 6 else 5

  let () = if Addr.map_end > Id.size_ck then failwith "PetriChip config: register map too big"

  let json () =
    let fields =
      List.map offsets ~f:(fun (n, (o, w)) ->
        Printf.sprintf "    \"%s\": {\"offset\": %d, \"width\": %d}" n o w)
      |> String.concat ~sep:",\n"
    in
    Printf.sprintf
      "{\n\
      \  \"places\": %d, \"rows\": %d, \"timed\": %d, \"counters\": %d,\n\
      \  \"channels\": %d, \"fifo_depth\": %d, \"row_readback\": %b,\n\
      \  \"place_index_bits\": %d, \"counter_index_bits\": %d, \"channel_index_bits\": %d,\n\
      \  \"cfg_bits\": %d, \"words_per_row\": %d, \"delay_word\": %d,\n\
      \  \"fields\": {\n%s\n  },\n\
      \  \"regs\": {\"ID\": %d, \"CTRL\": %d, \"STATUS\": %d, \"PIN_OUT\": %d, \"PIN_OE\": %d,\n\
      \    \"PIN_IN\": %d, \"CHAN\": %d, \"COUNTER\": %d, \"ROW_SEL\": %d,\n\
      \    \"ROW_DATA\": %d, \"MARK\": %d, \"TOKEN_SET\": %d, \"TOKEN_CLR\": %d, \"FIRED\": %d}\n\
       }\n"
      C.places C.rows C.timed C.counters C.channels C.fifo_depth C.row_readback pb cb
      kb cfg_bits words delay_word fields Addr.id Addr.ctrl Addr.status Addr.pin_out
      Addr.pin_oe Addr.pin_in Addr.chan_base Addr.counter_base Addr.row_sel
      Addr.row_data Addr.mark Addr.token_set Addr.token_clr Addr.fired
  ;;
end
