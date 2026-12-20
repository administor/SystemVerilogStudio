//----------------------------------------------------------------------
//   SVStudio uvm_compat -- Verilator HDL backend for the UVM DPI layer.
//
//   Licensed under the Apache License, Version 2.0 (the "License"); you
//   may not use this file except in compliance with the License.  You may
//   obtain a copy of the License at
//
//       http://www.apache.org/licenses/LICENSE-2.0
//
//   Distributed on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF
//   ANY KIND, either express or implied.
//----------------------------------------------------------------------
//
// Accellera UVM ships HDL backdoor backends for VCS, Questa and INCA only;
// `uvm_hdl.c` hard-`#error`s on every other simulator.  This file is the
// missing fourth backend so that the *unmodified* UVM class library can be
// elaborated and linked by Verilator (open-source flow).
//
// It is implemented against the IEEE 1800 VPI subset that Verilator
// actually provides.  Two honesty rules are enforced (see MEMORY.md
// "空头支票铁律" -- never claim a capability you do not have):
//
//   1. A signal is only reachable when the design was verilated with
//      `--vpi` *and* the signal carries a `/*verilator public_flat_rw*/`
//      attribute.  When `vpi_handle_by_name()` fails we return 0 (failure)
//      and print an actionable message -- we never silently report success.
//
//   2. Verilator's VPI has no force/release primitive.  `uvm_hdl_force()`
//      therefore degrades to a *deposit* and says so, once, on stderr.
//      Because the "force" was really a deposit there is nothing to undo,
//      so `uvm_hdl_release()` succeeds without touching the signal -- the
//      emitted warning documents that difference in semantics.
//
// Nothing here is required for a plain `run_test()` UVM testbench; the
// backdoor API is only exercised by `uvm_reg` backdoor access.
//----------------------------------------------------------------------

#include <stdio.h>

#ifndef UVM_HDL_MAX_WIDTH
#define UVM_HDL_MAX_WIDTH 1024
#endif

// uvm_hdl_data_t is `logic [UVM_HDL_MAX_WIDTH-1:0]`, which crosses DPI as an
// array of this many s_vpi_vecval chunks.
#define UVM_HDL_VLTR_MAX_CHUNKS ((UVM_HDL_MAX_WIDTH + 31) / 32)

static int uvm_hdl_vltr_warned_force = 0;
static int uvm_hdl_vltr_warned_release = 0;

// Locate a signal without complaining -- used by the probe entry point.
static vpiHandle uvm_hdl_vltr_find(char *path)
{
    if (path == NULL) return NULL;
    return vpi_handle_by_name((PLI_BYTE8 *)path, NULL);
}

// Locate a signal and explain *how to fix it* when the lookup fails.
static vpiHandle uvm_hdl_vltr_lookup(char *path)
{
    vpiHandle handle = uvm_hdl_vltr_find(path);
    if (handle == NULL) {
        fprintf(stderr,
                "UVM_ERROR [uvm_hdl_verilator] cannot resolve HDL path '%s'. "
                "Under Verilator a backdoor path is only visible when the "
                "model is built with --vpi and the signal is tagged "
                "/*verilator public_flat_rw*/.\n",
                path == NULL ? "(null)" : path);
        fflush(stderr);
    }
    return handle;
}

// Number of 32-bit chunks actually occupied by the signal, clamped to the
// buffer the SystemVerilog side handed us.
static int uvm_hdl_vltr_chunks(vpiHandle handle)
{
    int size = (int)vpi_get(vpiSize, handle);
    int chunks;
    if (size <= 0) size = 1;
    chunks = (size + 31) / 32;
    if (chunks > UVM_HDL_VLTR_MAX_CHUNKS) chunks = UVM_HDL_VLTR_MAX_CHUNKS;
    return chunks;
}

static void uvm_hdl_vltr_clear(p_vpi_vecval value)
{
    int i;
    for (i = 0; i < UVM_HDL_VLTR_MAX_CHUNKS; i++) {
        value[i].aval = 0;
        value[i].bval = 0;
    }
}

int uvm_hdl_check_path(char *path)
{
    return (uvm_hdl_vltr_find(path) != NULL) ? 1 : 0;
}

int uvm_hdl_read(char *path, p_vpi_vecval value)
{
    s_vpi_value val;
    vpiHandle handle;
    int i, chunks;

    if (value == NULL) return 0;
    handle = uvm_hdl_vltr_lookup(path);
    if (handle == NULL) return 0;

    uvm_hdl_vltr_clear(value);
    chunks = uvm_hdl_vltr_chunks(handle);

    val.format = vpiVectorVal;
    vpi_get_value(handle, &val);
    if (val.format != vpiVectorVal || val.value.vector == NULL) {
        fprintf(stderr,
                "UVM_ERROR [uvm_hdl_verilator] vpi_get_value() returned no "
                "vector for '%s'.\n", path);
        fflush(stderr);
        return 0;
    }

    for (i = 0; i < chunks; i++) {
        value[i].aval = val.value.vector[i].aval;
        value[i].bval = val.value.vector[i].bval;
    }
    return 1;
}

int uvm_hdl_deposit(char *path, p_vpi_vecval value)
{
    s_vpi_value val;
    vpiHandle handle;

    if (value == NULL) return 0;
    handle = uvm_hdl_vltr_lookup(path);
    if (handle == NULL) return 0;

    val.format = vpiVectorVal;
    val.value.vector = value;
    vpi_put_value(handle, &val, NULL, vpiNoDelay);
    return 1;
}

int uvm_hdl_force(char *path, p_vpi_vecval value)
{
    if (!uvm_hdl_vltr_warned_force) {
        uvm_hdl_vltr_warned_force = 1;
        fprintf(stderr,
                "UVM_WARNING [uvm_hdl_verilator] Verilator's VPI has no force "
                "primitive; uvm_hdl_force() is degraded to a deposit. The "
                "value will be overwritten by the next RTL assignment.\n");
        fflush(stderr);
    }
    return uvm_hdl_deposit(path, value);
}

int uvm_hdl_release_and_read(char *path, p_vpi_vecval value)
{
    if (!uvm_hdl_vltr_warned_release) {
        uvm_hdl_vltr_warned_release = 1;
        fprintf(stderr,
                "UVM_WARNING [uvm_hdl_verilator] uvm_hdl_release_and_read() "
                "only reads: the preceding force was a deposit, so there is "
                "nothing to release.\n");
        fflush(stderr);
    }
    return uvm_hdl_read(path, value);
}

int uvm_hdl_release(char *path)
{
    if (!uvm_hdl_vltr_warned_release) {
        uvm_hdl_vltr_warned_release = 1;
        fprintf(stderr,
                "UVM_WARNING [uvm_hdl_verilator] uvm_hdl_release() is a no-op: "
                "the preceding force was a deposit, so there is nothing to "
                "release.\n");
        fflush(stderr);
    }
    // Report success only when the path is real -- an unknown path is still
    // a failure, exactly as the vendor backends behave.
    return (uvm_hdl_vltr_find(path) != NULL) ? 1 : 0;
}
