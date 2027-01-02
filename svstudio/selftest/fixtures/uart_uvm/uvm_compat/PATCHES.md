# `uvm_compat` — Accellera UVM 1.2 patched for Verilator 5.030–5.054

## What this is

A vendored copy of the **Accellera UVM 1.2** class library (155 files under
`src/`), carrying the smallest possible set of source edits that let it
elaborate on **Verilator 5.030–5.054**. It exists so the UART-UVM fixture is
*self-contained*: the project descriptor points at `uvm_compat`, not at a
machine-specific simulator install.

* **Upstream**: Accellera UVM 1.2, as bundled with ModelSim ASE 20.1
  (`<modelsim>/verilog_src/uvm-1.2/src`) — byte-identical to the Accellera
  release.
* **License**: Apache-2.0 (see `LICENSE.txt` / `NOTICE.txt`, copied verbatim
  from upstream). Apache-2.0 permits redistribution of modified copies as long
  as the license, the notices, and a statement of changes are kept — this file
  is that statement of changes.
* **Not** a fork to be maintained: it tracks exactly one upstream release and
  only carries Verilator work-arounds.

## Why patches are needed at all

Verilator's own maintainers state that UVM support is *"not even in beta"*
(verilator#4885, #1538) and that the `reg/` subtree is untested. Every edit
below works around a **Verilator limitation**, never a UVM bug, and each was
reduced to the minimum text that keeps UVM semantics intact.

## Ground rule: no semantic rewrites

An earlier attempt replaced UVM's macro stringification — `` `"ARG`" `` — with
the *literal* string `"ARG"` across nine macro/def files. That compiles, but it
guts the library: every class would report `get_type_name() == "T"` and register
with the factory under the literal name `"S"`. It was also unnecessary —
`verilator -E` proves 5.030 expands `` `"T`" ``, `` `"pre``SFX`" `` and
`` `"ARG``.size`" `` correctly. **All of those edits have been reverted**; the
macro layer is now byte-identical to upstream.

## The patches (16 modified files, 2 added files)

### A. Constructor-call syntax — Verilator rejects scoped `new`

Verilator 5.030 parses `Type v = new(args);` (LHS type inference) but rejects
`return new(args);`, `Class::new(args)` and `Class::type_id::create(...)` in
these positions (`syntax error, unexpected new-then-paren` / `type_id not
found` when the class is only forward-declared at the call site).

| File | Change |
|------|--------|
| `base/uvm_tr_stream.svh:585` | `return uvm_text_recorder::type_id::create(name);` → `uvm_text_recorder rec = new(name); return rec;` |
| `base/uvm_tr_database.svh:368` | `uvm_text_tr_stream m_stream = uvm_text_tr_stream::type_id::create(name);` → `... = new(name);` |
| `base/uvm_phase.svh:886` | `new_node.phase_done = uvm_objection::type_id::create({...});` → `uvm_objection obj = new({...}); new_node.phase_done = obj;` |
| `reg/uvm_reg_adapter.svh:184` | `uvm_tlm_gp gp = uvm_tlm_gp::type_id::create("tlm_gp",, this.get_full_name());` → `uvm_tlm_gp gp = new("tlm_gp");` |
| `reg/uvm_reg_predictor.svh:120` | `BUSTYPE t; t = BUSTYPE::type_id::create("t");` → `BUSTYPE t = new("t");` |
| `reg/sequences/uvm_reg_mem_built_in_seq.svh:107` | `uvm_mem_access_seq seq = uvm_mem_access_seq::type_id::create(...);` → `... = new(...);` |

> **Known deviation.** These six objects are now constructed directly instead of
> through the factory, so a `set_type_override` on *these specific internal
> types* (text recorder, text stream, phase objection, reg-adapter TLM GP,
> predictor bus item, built-in mem-access sequence) will not take effect. User
> components, sequences and transactions are unaffected — they still go through
> `type_id::create` as normal.

### B. `uvm_phase_state_change` extracted to its own include — *added file*

`base/uvm_phase_state_change.svh` (new) holds the class verbatim; it is removed
from `uvm_phase.svh` and `` `include ``d from `base/uvm_base.svh` right after
`uvm_registry.svh` (not `uvm_object.svh`: Verilator 5.054 enforces IEEE
1800-2023 6.18 declaration order, and `uvm_phase_state_change` uses the
`uvm_object_utils` macro which references `uvm_object_registry`).

*Why*: in its original position — inline, immediately before the ~3000-line
`uvm_phase` class — Verilator hits an internal `Typedef not linked` failure on
the self-referential `type_id` typedef created by `` `uvm_object_utils ``
(same class of failure as verilator#4885 on `uvm_reg_cvr_t`). Declaring the
class early, in a clean context, links fine. Nothing about the class itself
changed.

### C. Other single-construct work-arounds

| File | Change | Verilator limitation |
|------|--------|----------------------|
| `base/uvm_base.svh:48` | `` `include "base/uvm_phase_state_change.svh" `` added after `uvm_registry.svh` | see B |
| `base/uvm_callback.svh:200` | local variable `T this_type` renamed to `T m_this` | a local may not shadow the class's `this_type` typedef |
| `base/uvm_component.svh:3617` | `#setting.offset;` → `#(setting.offset);` | delay control on a member select needs parentheses |
| `base/uvm_printer.svh:1147,1173,1193,1212` | bind `string sep = knobs.separator;` / `string rv = row.val;` before indexing | `Unsupported: String array operation on non-variable` — `str[i]` only works on a plain variable, not a member chain |
| `base/uvm_traversal.svh:245,257,283` | `static chandle compiled_regex` hoisted from inside `visit()` to a class member | `visit.compiled_regex` hierarchical reference into a function-local static is unsupported |
| `seq/uvm_sequencer.svh:33` | `typedef uvm_sequencer#(REQ,RSP) this_type;` → `typedef uvm_sequencer#(REQ) this_type;` | Verilator collapses the defaulted `RSP=REQ` parameter for `this` (`uvm_sequencer__Tz52`) but keeps both for an explicit two-arg reference (`..._TBz52`), so the two never compare equal (`CLASSREFDTYPE`). Single-arg form matches the collapsed encoding; `RSP` still defaults to `REQ`. |
| `macros/uvm_version_defines.svh:90` | nested-backtick `UVM_VERSION_STRING` construction → literal `"UVM-1.2"` | the upstream form nests `` ``` `` inside `` `"…`" ``; the literal is the exact string the macro produces |
| `uvm_pkg.sv:28` | ModelSim attribute `(* mti_design_element_load_message = ... *)` removed | vendor-specific attribute, meaningless outside ModelSim |

### D. DPI-C layer — a Verilator HDL backend (*1 added file, 2 modified*)

The patches above only get UVM to *elaborate*. Linking then fails, because
`uvm_pkg` imports ~14 `DPI-C` functions whose bodies are C, and upstream UVM
compiles that C only for three commercial simulators:

```
undefined reference to `uvm_glob_to_re' / `uvm_re_match' / `uvm_hdl_read' ...
```

| File | Change | Why |
|------|--------|-----|
| `dpi/uvm_hdl.c:23-35` | added a `#ifdef VERILATOR` branch that includes `uvm_hdl_verilator.c`, ahead of the `#error "hdl vendor backend is missing"` fallback | upstream dispatches to VCS / Questa / INCA only, so *any* open-source simulator hits the `#error` |
| `dpi/uvm_dpi.h:32` | `#include "veriuser.h"` wrapped in `#ifndef VERILATOR` | `veriuser.h` is a Cadence/Verilog-XL legacy TF header; Verilator ships only the IEEE headers (`vpi_user.h`, `svdpi.h`, `sv_vpi_user.h`). Nothing in the UVM DPI layer references a TF symbol. |
| `dpi/uvm_hdl_verilator.c` (**new**) | the missing fourth backend: the six `uvm_hdl_*` functions on Verilator's VPI subset | see honesty notes below |

Two deliberate limitations, both **announced at runtime rather than faked**:

* A backdoor path only resolves when the model is built with `--vpi` *and* the
  signal carries `/*verilator public_flat_rw*/`. On a failed lookup the backend
  returns 0 and prints how to fix it — it never reports a phantom success.
* Verilator's VPI has no force/release primitive, so `uvm_hdl_force()` degrades
  to a **deposit** and says so once on stderr; `uvm_hdl_release()` is then a
  no-op (there is nothing to undo) but still fails on an unknown path.

None of this is needed for a plain `run_test()` testbench — the backdoor API is
only exercised by `uvm_reg` backdoor access.

**Build wiring** (handled automatically by `VerilatorSimulatorAdapter` whenever
`uvm_home` is set, so the GUI "Simulate" button just works):

```
--vpi  -CFLAGS "-DVERILATOR -DDPI_DLLISPEC= -DPLI_DLLISPEC= -I<uvm_home>/src/dpi"
       <uvm_home>/src/dpi/uvm_dpi.cc
```

`DPI_DLLISPEC` / `PLI_DLLISPEC` are emptied because on Windows toolchains
(Cygwin, MinGW, MSVC) `svdpi.h` and `vpi_user.h` decorate every declaration
with `__declspec(dllimport)`. The DPI object then asks the linker for
`__imp_vpi_handle_by_name` while Verilator's runtime defines the plain symbol —
another `undefined reference` wall, this one *after* the UVM symbols already
resolved. We link statically into a single executable, so the import
decoration is simply wrong. Both macros are `#ifndef`-guarded and already
empty on Unix, so this is a no-op on Linux/macOS.

## Testbench-side change (outside this tree)

`top/virtual_sequencer.sv` extends `uvm_sequencer#(uvm_sequence_item)` directly
instead of the `uvm_virtual_sequencer` alias — Verilator reports
`Unsupported: TYPEDEF … in AstClassExtends` when a typedef is used as a base
class. Semantically identical (`uvm_virtual_sequencer` *is* that typedef).

## Verifying / refreshing this tree

```bash
# audit every file against a pristine upstream UVM 1.2 (CI-friendly exit code)
python uvm_compat/check_patches.py
python uvm_compat/check_patches.py --diff base/uvm_phase.svh   # one file's patch

# elaborate the whole library + testbench (no C++ build, ~1 min)
verilator --lint-only --timing --top-module top -Wno-fatal \
  -Iuvm_compat/src -Itop -Irtl uvm_compat/src/uvm_pkg.sv <rtl+tb files>
# expected: 0 errors (warnings are waived by the project descriptor)

# full build (generate C++ -> parallel compile -> uart_uvm.exe)
./build_verilator.sh -c
```

Verilator makes warnings fatal by default; the 1738 warnings this library emits
(`WIDTHTRUNC`, `SYMRSVDWORD`, …) are waived in `.svproject.verilator.json`
rather than by editing UVM.
