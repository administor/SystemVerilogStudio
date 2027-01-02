// -*- mode: C++; c-file-style: "cc-mode" -*-
//*************************************************************************
// DESCRIPTION: Verilator: SVStudio fork -- HDL-level pause API
//
// Code available from: https://verilator.org
//
//*************************************************************************
//
// Copyright 2003-2024 by Wilson Snyder. This program is free software; you
// can redistribute it and/or modify it under the terms of either the GNU
// Lesser General Public License Version 3 or the Perl Artistic License
// Version 2.0.
// SPDX-License-Identifier: LGPL-3.0-only OR Artistic-2.0
//
//*************************************************************************
///
/// \file
/// \brief SVStudio fork: HDL-level pause API for the Verilated runtime.
///
/// Lets an external tool (SystemVerilogStudio) or in-process host code stop a
/// running --binary model at an HDL time-slot boundary, inspect signal values,
/// step one or more HDL time slots, run to an absolute simulation time and
/// resume.  The model is frozen *after* eval() has settled the current time
/// slot, so every value read while paused is a consistent HDL state.
///
/// Two layers:
///
/// 1. In-process C++ API (namespace VerilatedPause below).  These functions
///    are safe to call from another thread of the same process; requests are
///    picked up at the next HDL time-slot boundary.
///
/// 2. Out-of-process control channel (used by SVStudio).  Enabled with
///    environment variables, no command line flags needed:
///      SVSTUDIO_PAUSE_PORT=<port>       0 = pick an ephemeral port
///      SVSTUDIO_PAUSE_PORTFILE=<path>   file receiving the bound port number
///      SVSTUDIO_PAUSE_START_PAUSED=1    pause before the first time step
///
///    The channel is a 127.0.0.1 TCP socket talking a line protocol:
///      C: PAUSE | RESUME | STEP <n> | RUNTO <ticks> | STEPTIME <ticks>
///         | STATUS | INFO | GET <signal> | PING | QUIT | STOP
///      S: OK ... | ERR <code> ...
///    On connect the model sends the greeting line "SVSTUDIO_PAUSE 1".
///
/// The checkpoint hook is emitted into the generated main loop
/// (V3EmitCMain.cpp); when SVSTUDIO_PAUSE_PORT is unset the only cost is one
/// predictable branch per time step.
///
/// GET <signal> reads HDL signal values through Verilator's VPI and therefore
/// requires the model to be verilated with --vpi --public-flat-rw (so every
/// signal is registered in the VPI scope tables).  Without --vpi, pause /
/// resume / step / runto still work and GET answers ERR vpi_unavailable.
///
//*************************************************************************

#ifndef VERILATOR_VERILATED_PAUSE_H_
#define VERILATOR_VERILATED_PAUSE_H_

#include "verilatedos.h"

#include <cstdint>

class VerilatedContext;

namespace VerilatedPause {

// ---------------------------------------------------------------------------
// In-process control API (thread-safe requests, acted on at HDL boundaries)
// ---------------------------------------------------------------------------

/// Ask the simulation to pause at the next HDL time-slot boundary.
void requestPause();
/// Resume a paused simulation (cancels any pending step/run-to request).
void resume();
/// Advance \p steps evaluated HDL time slots from the current boundary, then
/// pause again.  With \p steps == 1 the simulation stops at the very next
/// settled time slot.
void step(uint64_t steps = 1);
/// Run until the simulation time reaches \p time (ticks of the context's
/// timeprecision), then pause at the first settled time slot at/after it.
void runTo(uint64_t time);
/// True while the simulation is parked at a paused boundary.
bool isPaused();
/// True when the pause service is active for this process.
bool isEnabled();
/// Disable the pause service and resume execution.
void stop();

/// True on platforms supporting fork()-based reverse execution (Cygwin/POSIX).
bool reverseAvailable();
/// Ask the simulation to step \p steps boundaries backwards (in-process API).
void back(uint64_t steps = 1);
/// Ask the simulation to rewind to \p time (ticks of timeprecision).
void rewind(uint64_t time);
/// Set a breakpoint on absolute simulation time \p time.
void breakpointTime(uint64_t time);
/// Set a breakpoint on \p namep matching \p valuep (or any change if null/empty).
void breakpointSignal(const char* namep, const char* valuep = nullptr);
/// Remove all breakpoints.
void clearBreakpoints();

// ---------------------------------------------------------------------------
// Hook called by the generated main loop
// ---------------------------------------------------------------------------

/// Called by the generated main loop once per evaluated HDL time slot, after
/// eval() and before advancing time.  Cheap no-op unless the pause service was
/// enabled through the environment.
void checkpoint(VerilatedContext* contextp);

}  // namespace VerilatedPause

#endif  // VERILATOR_VERILATED_PAUSE_H_
