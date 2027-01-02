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

#include "verilatedos.h"

// Winsock must be seen before windows.h (pulled in by verilatedos.h on native
// Windows).  Cygwin uses the POSIX socket API even though _WIN32 is defined.
#if defined(_WIN32) && !defined(__CYGWIN__)
# ifndef WIN32_LEAN_AND_MEAN
#  define WIN32_LEAN_AND_MEAN
# endif
# include <winsock2.h>
# include <ws2tcpip.h>
#endif

#include "verilated.h"
#include "verilated_pause.h"

#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#if defined(VM_PAUSE_VPI) && VM_PAUSE_VPI
// The VPI runtime (verilated_vpi.cpp) is linked into the same model binary, so
// its entry points must be called directly.  On Cygwin/MinGW the stock VPI/SVDPI
// headers declare them __declspec(dllimport), which would turn every call here
// into an unresolved __imp_* import reference.  Blank the import specifiers
// (hosted toolchains define them empty anyway).
# ifndef DPI_DLLISPEC
#  define DPI_DLLISPEC
# endif
# ifndef PLI_DLLISPEC
#  define PLI_DLLISPEC
# endif
# include "verilated_vpi.h"
# include "vltstd/sv_vpi_user.h"
#endif

#if defined(_WIN32) && !defined(__CYGWIN__)
# define VL_PAUSE_WIN32 1
#else
# include <arpa/inet.h>
# include <fcntl.h>
# include <netinet/in.h>
# include <poll.h>
# include <sys/select.h>
# include <sys/socket.h>
# include <sys/types.h>
# include <unistd.h>
#endif

namespace {

#if defined(VL_PAUSE_WIN32)
using VlPauseSock = SOCKET;
static const VlPauseSock VL_PAUSE_BAD_SOCK = INVALID_SOCKET;
#else
using VlPauseSock = int;
static const VlPauseSock VL_PAUSE_BAD_SOCK = -1;
#endif

static const char* const VL_PAUSE_GREETING = "SVSTUDIO_PAUSE 1\n";

// ---------------------------------------------------------------------------
// Pause state -- owned by the simulation thread; external threads only touch
// the atomics requesting a transition.
// ---------------------------------------------------------------------------
struct PauseState final {
    bool inited = false;
    bool enabled = false;
    bool paused = false;
    VlPauseSock listenFd = VL_PAUSE_BAD_SOCK;
    VlPauseSock clientFd = VL_PAUSE_BAD_SOCK;
    int port = 0;
    // Step budget: -1 => not stepping; >0 => remaining checkpoints before
    // pausing; 0 => pause at the next checkpoint.
    int64_t stepRemaining = -1;
    bool stopTimeSet = false;
    uint64_t stopTime = 0;
    std::string rx;

    std::atomic<bool> pauseReq{false};
    std::atomic<bool> resumeReq{false};
    std::atomic<int64_t> stepReq{-1};
    std::atomic<uint64_t> runToReq{0};
    std::atomic<bool> runToSet{false};
    std::atomic<bool> stopReq{false};
};

PauseState s_state;

// ---------------------------------------------------------------------------
// Small socket helpers
// ---------------------------------------------------------------------------
static bool vlSockValid(VlPauseSock s) { return s != VL_PAUSE_BAD_SOCK; }

static void vlSockClose(VlPauseSock& s) {
    if (!vlSockValid(s)) return;
#if defined(VL_PAUSE_WIN32)
    ::closesocket(s);
#else
    ::close(s);
#endif
    s = VL_PAUSE_BAD_SOCK;
}

static bool vlSockSetNonBlocking(VlPauseSock s) {
#if defined(VL_PAUSE_WIN32)
    u_long on = 1;
    return ::ioctlsocket(s, FIONBIO, &on) == 0;
#else
    const int flags = ::fcntl(s, F_GETFL, 0);
    if (flags < 0) return false;
    return ::fcntl(s, F_SETFL, flags | O_NONBLOCK) == 0;
#endif
}

// Wait until \p s is readable.  timeoutMs < 0 => block indefinitely.
static bool vlSockReadable(VlPauseSock s, int timeoutMs) {
    if (!vlSockValid(s)) return false;
    fd_set rfds;
    FD_ZERO(&rfds);
    FD_SET(s, &rfds);
    struct timeval tv;
    struct timeval* tvp = nullptr;
    if (timeoutMs >= 0) {
        tv.tv_sec = timeoutMs / 1000;
        tv.tv_usec = (timeoutMs % 1000) * 1000;
        tvp = &tv;
    }
#if defined(VL_PAUSE_WIN32)
    const int n = ::select(0, &rfds, nullptr, nullptr, tvp);
#else
    int n;
    do {
        n = ::select(s + 1, &rfds, nullptr, nullptr, tvp);
    } while (n < 0 && errno == EINTR);
#endif
    return n > 0;
}

static bool vlSockSendAll(VlPauseSock s, const std::string& text) {
    if (!vlSockValid(s)) return false;
    size_t off = 0;
    while (off < text.size()) {
#if defined(VL_PAUSE_WIN32)
        const int flags = 0;
#elif defined(MSG_NOSIGNAL)
        const int flags = MSG_NOSIGNAL;
#else
        const int flags = 0;
#endif
        const size_t remain = text.size() - off;
        const int chunk = static_cast<int>(remain > 65536 ? 65536 : remain);
        const auto n = ::send(s, text.data() + off, chunk, flags);
        if (n <= 0) return false;
        off += static_cast<size_t>(n);
    }
    return true;
}

// Returns bytes read, 0 on orderly shutdown, -1 on would-block/error.
static int vlSockRecv(VlPauseSock s, char* buf, int cap) {
    if (!vlSockValid(s)) return -1;
    const auto n = ::recv(s, buf, cap, 0);
    if (n == 0) return 0;
    if (n < 0) return -1;
    return static_cast<int>(n);
}

static void vlSockStartup() {
#if defined(VL_PAUSE_WIN32)
    static bool s_started = false;
    if (!s_started) {
        WSADATA wsa;
        ::WSAStartup(MAKEWORD(2, 2), &wsa);
        s_started = true;
    }
#endif
}

static VlPauseSock vlSockListen(int wantPort, int* outPort) {
    vlSockStartup();
    VlPauseSock fd = ::socket(AF_INET, SOCK_STREAM, 0);
    if (!vlSockValid(fd)) return VL_PAUSE_BAD_SOCK;
    int on = 1;
    ::setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, reinterpret_cast<const char*>(&on),
                 sizeof(on));
    sockaddr_in addr;
    std::memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons(static_cast<unsigned short>(wantPort));
    if (::bind(fd, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        vlSockClose(fd);
        return VL_PAUSE_BAD_SOCK;
    }
    if (::listen(fd, 8) != 0) {
        vlSockClose(fd);
        return VL_PAUSE_BAD_SOCK;
    }
    sockaddr_in bound;
    std::memset(&bound, 0, sizeof(bound));
#if defined(VL_PAUSE_WIN32)
    int len = sizeof(bound);
#else
    socklen_t len = sizeof(bound);
#endif
    if (::getsockname(fd, reinterpret_cast<sockaddr*>(&bound), &len) == 0) {
        *outPort = ntohs(bound.sin_port);
    } else {
        *outPort = wantPort;
    }
    vlSockSetNonBlocking(fd);
    return fd;
}

// ---------------------------------------------------------------------------
// String helpers
// ---------------------------------------------------------------------------
static std::string vlTrim(const std::string& in) {
    size_t b = 0;
    size_t e = in.size();
    while (b < e && (in[b] == ' ' || in[b] == '\t' || in[b] == '\r' || in[b] == '\n')) ++b;
    while (e > b && (in[e - 1] == ' ' || in[e - 1] == '\t' || in[e - 1] == '\r'
                     || in[e - 1] == '\n'))
        --e;
    return in.substr(b, e - b);
}

static std::string vlUpper(std::string in) {
    for (size_t i = 0; i < in.size(); ++i) {
        if (in[i] >= 'a' && in[i] <= 'z') in[i] = static_cast<char>(in[i] - 'a' + 'A');
    }
    return in;
}

static bool vlParseU64(const std::string& arg, uint64_t* out) {
    if (arg.empty()) return false;
    char* endp = nullptr;
    errno = 0;
    const unsigned long long v = std::strtoull(arg.c_str(), &endp, 0);
    if (errno != 0 || endp == arg.c_str() || *endp != '\0') return false;
    *out = static_cast<uint64_t>(v);
    return true;
}

static std::string vlNum(uint64_t v) { return std::to_string(static_cast<unsigned long long>(v)); }

static long long vlPid() {
#if defined(VL_PAUSE_WIN32)
    return static_cast<long long>(::GetCurrentProcessId());
#else
    return static_cast<long long>(::getpid());
#endif
}

#if defined(VM_PAUSE_VPI) && VM_PAUSE_VPI
static std::string vlPercentEncode(const std::string& raw) {
    static const char* const hex = "0123456789ABCDEF";
    std::string out;
    out.reserve(raw.size());
    for (size_t i = 0; i < raw.size(); ++i) {
        const unsigned char c = static_cast<unsigned char>(raw[i]);
        if (c > 0x20 && c < 0x7f && c != '%') {
            out.push_back(static_cast<char>(c));
        } else {
            out.push_back('%');
            out.push_back(hex[(c >> 4) & 15]);
            out.push_back(hex[c & 15]);
        }
    }
    return out;
}
#endif

// ---------------------------------------------------------------------------
// Replies
// ---------------------------------------------------------------------------
static void vlReply(const std::string& text) {
    PauseState& s = s_state;
    if (!vlSockValid(s.clientFd)) return;
    if (!vlSockSendAll(s.clientFd, text + "\n")) {
        // Peer vanished mid-reply; drop the connection.
        vlSockClose(s.clientFd);
        s.rx.clear();
    }
}

static std::string vlStateWord(const PauseState& s) { return s.paused ? "paused" : "running"; }

static std::string vlStatusFields(const PauseState& s, VerilatedContext* ctx) {
    std::string out;
    out += "state=" + vlStateWord(s);
    out += " time=" + vlNum(ctx ? ctx->time() : 0);
    out += " step=" + vlNum(s.stepRemaining > 0 ? static_cast<uint64_t>(s.stepRemaining) : 0);
    out += " stop=" + (s.stopTimeSet ? vlNum(s.stopTime) : std::string("-1"));
    return out;
}

static void vlCloseClient(PauseState& s) {
    vlSockClose(s.clientFd);
    s.rx.clear();
}

// ---------------------------------------------------------------------------
// Signal read (VPI)
// ---------------------------------------------------------------------------
static std::string vlGetSignal(const std::string& rawName) {
    const std::string name = vlTrim(rawName);
    if (name.empty()) return "ERR bad_arg signal name required";
#if defined(VM_PAUSE_VPI) && VM_PAUSE_VPI
    // A failed lookup/probe must never abort the simulation.
    VerilatedContext* const ctxp = Verilated::threadContextp();
    const bool oldFatal = ctxp ? ctxp->fatalOnVpiError() : false;
    if (ctxp) ctxp->fatalOnVpiError(false);
    vpiHandle handle = vpi_handle_by_name(const_cast<PLI_BYTE8*>(name.c_str()), nullptr);
    std::string used = name;
    if (!handle) {
        // Resolve convenience spellings.  Verilator names the top scope after the
        // top module, so "TOP.<sig>" (the customary spelling) as well as a name
        // without a scope prefix ("<sig>", "dut.<sig>") are retried under every
        // top-level scope.
        std::string base = name;
        if (base.compare(0, 4, "TOP.") == 0) base = base.substr(4);
        const VerilatedScopeNameMap* const namesp = ctxp ? ctxp->scopeNameMap() : nullptr;
        if (namesp && !base.empty()) {
            for (const auto& it : *namesp) {
                const char* const scopeName = it.first;
                if (!scopeName || std::strchr(scopeName, '.')) continue;  // top scopes only
                const std::string candidate = std::string(scopeName) + "." + base;
                handle = vpi_handle_by_name(const_cast<PLI_BYTE8*>(candidate.c_str()), nullptr);
                if (handle) {
                    used = candidate;
                    break;
                }
            }
        }
    }
    if (!handle) {
        if (ctxp) ctxp->fatalOnVpiError(oldFatal);
        return "ERR signal_not_found " + name;
    }
    s_vpi_value value;
    std::memset(&value, 0, sizeof(value));
    value.format = vpiBinStrVal;
    vpi_get_value(handle, &value);
    std::string body;
    std::string fmt = "bin";
    if (value.value.str && value.value.str[0]) {
        body = value.value.str;
    } else {
        // Not a packed 2-state vector: try a string value.
        std::memset(&value, 0, sizeof(value));
        value.format = vpiStringVal;
        vpi_get_value(handle, &value);
        if (value.value.str) {
            body = vlPercentEncode(std::string(value.value.str));
            fmt = "str";
        }
    }
    const int width = static_cast<int>(vpi_get(vpiSize, handle));
    if (ctxp) ctxp->fatalOnVpiError(oldFatal);
    if (body.empty() && fmt == "bin") {
        if (ctxp) ctxp->fatalOnVpiError(oldFatal);
        return "ERR unsupported_signal " + name;
    }
    std::string out = "OK name=" + used;
    out += " width=" + std::to_string(width);
    out += " format=" + fmt;
    out += " value=" + body;
    return out;
#else
    return "ERR vpi_unavailable (model not verilated with --vpi)";
#endif
}

// ---------------------------------------------------------------------------
// Command execution -- shared between running (non-blocking poll) and paused
// (blocking loop) states.
// ---------------------------------------------------------------------------
static void vlStopService(PauseState& s) {
    vlCloseClient(s);
    vlSockClose(s.listenFd);
    s.enabled = false;
    s.paused = false;
    s.stepRemaining = -1;
    s.stopTimeSet = false;
}

static void vlExecLine(PauseState& s, VerilatedContext* ctx, const std::string& rawLine) {
    const std::string line = vlTrim(rawLine);
    if (line.empty()) return;
    std::string cmd = line;
    std::string arg;
    const size_t sp = line.find_first_of(" \t");
    if (sp != std::string::npos) {
        cmd = line.substr(0, sp);
        arg = vlTrim(line.substr(sp + 1));
    }
    const std::string CMD = vlUpper(cmd);

    if (CMD == "PING") {
        vlReply("OK pong");
    } else if (CMD == "STATUS") {
        vlReply("OK " + vlStatusFields(s, ctx));
    } else if (CMD == "INFO") {
        std::string out = "OK " + vlStatusFields(s, ctx);
        out += " timeunit=" + std::to_string(ctx ? ctx->timeunit() : 0);
        out += " timeprecision=" + std::to_string(ctx ? ctx->timeprecision() : 0);
#if defined(VM_PAUSE_VPI) && VM_PAUSE_VPI
        out += " vpi=1";
#else
        out += " vpi=0";
#endif
        out += " port=" + std::to_string(s.port);
        out += " pid=" + std::to_string(vlPid());
        out += " protocol=1";
        vlReply(out);
    } else if (CMD == "PAUSE") {
        s.paused = true;
        s.stepRemaining = -1;
        s.stopTimeSet = false;
        vlReply("OK " + vlStatusFields(s, ctx));
    } else if (CMD == "RESUME") {
        s.paused = false;
        s.stepRemaining = -1;
        s.stopTimeSet = false;
        vlReply("OK " + vlStatusFields(s, ctx));
    } else if (CMD == "STEP") {
        uint64_t n = 1;
        if (!arg.empty() && !vlParseU64(arg, &n)) {
            vlReply("ERR bad_arg STEP takes a positive step count");
            return;
        }
        if (n == 0) {
            vlReply("ERR bad_arg STEP count must be >= 1");
            return;
        }
        s.paused = false;
        s.stepRemaining = static_cast<int64_t>(n);
        s.stopTimeSet = false;
        vlReply("OK " + vlStatusFields(s, ctx));
    } else if (CMD == "RUNTO" || CMD == "STEPTIME") {
        uint64_t v = 0;
        if (!vlParseU64(arg, &v)) {
            vlReply(std::string("ERR bad_arg ") + CMD + " takes a tick count");
            return;
        }
        uint64_t target = v;
        if (CMD == "STEPTIME") target = (ctx ? ctx->time() : 0) + v;
        const uint64_t now = ctx ? ctx->time() : 0;
        if (target <= now) {
            // Target already reached: stay where we are.
            vlReply("OK " + vlStatusFields(s, ctx));
            return;
        }
        s.paused = false;
        s.stepRemaining = -1;
        s.stopTimeSet = true;
        s.stopTime = target;
        vlReply("OK " + vlStatusFields(s, ctx));
    } else if (CMD == "GET") {
        vlReply(vlGetSignal(arg));
    } else if (CMD == "QUIT" || CMD == "CLOSE" || CMD == "EXIT") {
        vlReply("OK bye");
        vlCloseClient(s);
        // Closing the control connection while paused must not leave the
        // simulation parked forever: fall through as an implicit RESUME.
        if (s.paused) {
            s.paused = false;
            s.stepRemaining = -1;
            s.stopTimeSet = false;
        }
    } else if (CMD == "STOP" || CMD == "SHUTDOWN") {
        vlReply("OK stopped=1");
        vlStopService(s);
    } else {
        vlReply("ERR unknown_command " + cmd);
    }
}

// Non-blocking (timeoutMs == 0) or blocking-up-to-timeout socket servicing.
static void vlServiceSockets(PauseState& s, VerilatedContext* ctx, int timeoutMs) {
    if (!s.enabled) return;
    // Accept a new control connection (replacing any stale one).
    if (vlSockReadable(s.listenFd, 0)) {
#if defined(VL_PAUSE_WIN32)
        const VlPauseSock c = ::accept(s.listenFd, nullptr, nullptr);
#else
        const VlPauseSock c = ::accept(s.listenFd, nullptr, nullptr);
#endif
        if (vlSockValid(c)) {
            if (vlSockValid(s.clientFd)) vlCloseClient(s);
            s.clientFd = c;
            vlSockSetNonBlocking(c);
            vlSockSendAll(s.clientFd, VL_PAUSE_GREETING);
        }
    }
    if (!vlSockValid(s.clientFd)) {
        if (timeoutMs > 0) {
            // Nothing to wait for except new connections; sleep in small
            // slices so the in-process request flags stay responsive.
            const int slice = timeoutMs > 25 ? 25 : timeoutMs;
            vlSockReadable(s.listenFd, slice);
        }
        return;
    }
    if (!vlSockReadable(s.clientFd, timeoutMs)) return;
    char buf[4096];
    for (;;) {
        const int n = vlSockRecv(s.clientFd, buf, sizeof(buf));
        if (n == 0) {
            // Peer closed the connection.
            vlCloseClient(s);
            if (s.paused) {
                s.paused = false;
                s.stepRemaining = -1;
                s.stopTimeSet = false;
            }
            return;
        }
        if (n < 0) return;  // would-block / error
        s.rx.append(buf, static_cast<size_t>(n));
        size_t nl;
        while ((nl = s.rx.find('\n')) != std::string::npos) {
            const std::string line = s.rx.substr(0, nl);
            s.rx.erase(0, nl + 1);
            vlExecLine(s, ctx, line);
            if (!s.enabled || !vlSockValid(s.clientFd)) return;
        }
        if (n < static_cast<int>(sizeof(buf))) return;
    }
}

// Blocking parked state: serve commands until resumed/stepped/stopped.
static void vlPausedLoop(PauseState& s, VerilatedContext* ctx) {
    while (s.paused && s.enabled) {
        if (s.stopReq.exchange(false)) {
            vlStopService(s);
            return;
        }
        if (s.resumeReq.exchange(false)) {
            s.paused = false;
            s.stepRemaining = -1;
            s.stopTimeSet = false;
            return;
        }
        const int64_t sr = s.stepReq.exchange(-1);
        if (sr > 0) {
            s.paused = false;
            s.stepRemaining = sr;
            s.stopTimeSet = false;
            return;
        }
        if (s.runToSet.exchange(false)) {
            const uint64_t t = s.runToReq.load();
            const uint64_t now = ctx ? ctx->time() : 0;
            if (t > now) {
                s.paused = false;
                s.stepRemaining = -1;
                s.stopTimeSet = true;
                s.stopTime = t;
                return;
            }
        }
        if (s.pauseReq.exchange(false)) {
            // Already paused; keep waiting.
        }
        vlServiceSockets(s, ctx, 25);
    }
}

// ---------------------------------------------------------------------------
// Lazy service initialisation (reads environment once)
// ---------------------------------------------------------------------------
static void vlInitService(PauseState& s) {
    s.inited = true;
    const char* const portEnv = std::getenv("SVSTUDIO_PAUSE_PORT");
    if (!portEnv || !*portEnv) {
        s.enabled = false;
        return;
    }
    errno = 0;
    long want = std::strtol(portEnv, nullptr, 10);
    if (want < 0 || want > 65535) want = 0;
    int bound = 0;
    const VlPauseSock fd = vlSockListen(static_cast<int>(want), &bound);
    if (!vlSockValid(fd)) {
        std::fprintf(stderr,
                     "%%Warning: SVStudio pause API: cannot listen on 127.0.0.1:%ld (%s)\n",
                     want, std::strerror(errno));
        s.enabled = false;
        return;
    }
    s.listenFd = fd;
    s.port = bound;
    s.enabled = true;
    const char* const portFile = std::getenv("SVSTUDIO_PAUSE_PORTFILE");
    if (portFile && *portFile) {
        std::FILE* const fp = std::fopen(portFile, "wb");
        if (fp) {
            std::fprintf(fp, "%d\n", bound);
            std::fclose(fp);
        }
    }
    const char* const startPaused = std::getenv("SVSTUDIO_PAUSE_START_PAUSED");
    if (startPaused && startPaused[0] == '1') s.paused = true;
}

}  // namespace

// ===========================================================================
// Public API
// ===========================================================================
namespace VerilatedPause {

void requestPause() { s_state.pauseReq.store(true); }

void resume() { s_state.resumeReq.store(true); }

void step(uint64_t steps) {
    if (steps == 0) return;
    s_state.stepReq.store(static_cast<int64_t>(steps));
}

void runTo(uint64_t time) {
    s_state.runToReq.store(time);
    s_state.runToSet.store(true);
}

bool isPaused() { return s_state.paused; }

bool isEnabled() { return s_state.enabled; }

void stop() { s_state.stopReq.store(true); }

void checkpoint(VerilatedContext* contextp) {
    PauseState& s = s_state;
    if (VL_UNLIKELY(!s.inited)) vlInitService(s);
    if (VL_LIKELY(!s.enabled)) return;
    VerilatedContext* const ctx = contextp ? contextp : Verilated::threadContextp();

    // In-process asynchronous requests (other threads of this process).
    if (VL_UNLIKELY(s.stopReq.exchange(false))) {
        vlStopService(s);
        return;
    }
    if (VL_UNLIKELY(s.pauseReq.exchange(false))) s.paused = true;
    if (VL_UNLIKELY(s.resumeReq.exchange(false))) {
        s.paused = false;
        s.stepRemaining = -1;
        s.stopTimeSet = false;
    }
    const int64_t sr = s.stepReq.exchange(-1);
    if (sr > 0) {
        s.paused = false;
        s.stepRemaining = sr;
        s.stopTimeSet = false;
    }
    if (VL_UNLIKELY(s.runToSet.exchange(false))) {
        const uint64_t t = s.runToReq.load();
        if (t > (ctx ? ctx->time() : 0)) {
            s.paused = false;
            s.stepRemaining = -1;
            s.stopTimeSet = true;
            s.stopTime = t;
        }
    }

    // Stop conditions for this boundary.
    if (!s.paused) {
        if (s.stopTimeSet && ctx && ctx->time() >= s.stopTime) {
            s.stopTimeSet = false;
            s.paused = true;
        } else if (s.stepRemaining > 0) {
            --s.stepRemaining;
            if (s.stepRemaining == 0) s.paused = true;
        }
    }

    // Serve pending control commands (non-blocking) before parking.
    if (!s.paused) vlServiceSockets(s, ctx, 0);
    if (s.paused) vlPausedLoop(s, ctx);
}

}  // namespace VerilatedPause
