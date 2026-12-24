(* `generate.exe`         Verilog for petrichip_core (Config.Ship) to stdout
                          (`make verilog` writes it to src/petrichip_core.v).
   `generate.exe -layout` row layout and register map as JSON, for sw/.
   `generate.exe -small`  Verilog of the small test build (Config.Small).
   `generate.exe -config NAME` / `-layout-config NAME`  Verilog / layout JSON of a
                          named preset in Config.presets (default spec mid big small). *)

open! Base
open Hardcaml
open Petrichip

let verilog ?(latch_cfg = false) create =
  let scope = Scope.create ~flatten_design:false () in
  let module C = Circuit.With_interface (Petrichip_core.I) (Petrichip_core.O) in
  let circuit = C.create_exn ~name:"petrichip_core" (create scope) in
  Rtl.print ~database:(Scope.circuit_database scope) Verilog circuit;
  (* the hand-written latch module the config instances refer to *)
  if latch_cfg then Stdio.print_string Cfg_latch.verilog
;;

let () =
  match Sys.get_argv () with
  | [| _; "-layout" |] ->
    let module L = Layout.Make (Config.Ship) in
    Stdio.print_string (L.json ())
  | [| _; "-layout-small" |] ->
    let module L = Layout.Make (Config.Small) in
    Stdio.print_string (L.json ())
  | [| _; ("-config" | "-layout-config") as mode; name |] ->
    (match List.Assoc.find Config.presets ~equal:String.equal name with
     | None ->
       Stdio.eprintf
         "unknown config %s (have: %s)\n"
         name
         (String.concat ~sep:" " (List.map Config.presets ~f:fst));
       Stdlib.exit 2
     | Some (module P : Config.S) ->
       if String.equal mode "-config"
       then (
         let module M = Petrichip_core.Make (P) in
         verilog ~latch_cfg:P.latch_cfg M.create)
       else (
         let module L = Layout.Make (P) in
         Stdio.print_string (L.json ())))
  | [| _; "-small" |] ->
    let module M = Petrichip_core.Make (Config.Small) in
    verilog ~latch_cfg:Config.Small.latch_cfg M.create
  | _ ->
    let module M = Petrichip_core.Make (Config.Ship) in
    verilog ~latch_cfg:Config.Ship.latch_cfg M.create
;;
