// -*- mode: C++; c-file-style: "cc-mode" -*-
//*************************************************************************
// DESCRIPTION: Verilator: SVStudio fork -- HDL-level pause & reverse debug API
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
//
// SVStudio fork extensions (patches 0004/0005):
//   * pause / resume / step / run-to at settled HDL time-slot boundaries
//   * VPI signal reads, scope/process tree, instance stack, variable dumps
//   * breakpoints (time / signal == value / signal != value / signal changed)
//   * reverse execution ("time travel") via a POSIX/Cygwin fork snapshot tree:
//     every forward advance forks a child that continues the simulation while
//     the parent stays frozen at its HDL boundary; a rewind unwinds the child
//     chain to the nearest frozen ancestor <= the requested time, then replays
//     forward to the exact target.  This preserves *all* C++ state (including
//     --timing coroutines, VPI, queues and heap objects), so it works for
//     designs that upstream --savable cannot serialize.
//
// Reverse mode is enabled with SVSTUDIO_PAUSE_REVERSE=1 (only on platforms with
// fork()).  Without it, the service has the original zero-overhead behavior.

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
// Scope/variable maps used by TREE / VARS / STACK (available with or without VPI).
#include "verilated_syms.h"

#include <atomic>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <vector>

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
// Verilator 5.054's --vpi makefile passes -U_vlog_startup_routines to the
// linker for dynamically loaded VPI plugins. A standalone --binary model has
// no plugin object to supply that symbol, so provide an empty bootstrap table.
extern "C" {
void (*vlog_startup_routines[])(void) = {nullptr};
}
#endif

#if defined(_WIN32) && !defined(__CYGWIN__)
# define VL_PAUSE_WIN32 1
#else
# include <arpa/inet.h>
# include <fcntl.h>
# include <netinet/in.h>
# include <poll.h>
# include <signal.h>
# include <sys/select.h>
# include <sys/socket.h>
# include <sys/stat.h>
# include <sys/types.h>
# include <sys/wait.h>
# include <unistd.h>
# if defined(__CYGWIN__) || defined(__unix__) || defined(__APPLE__)
#  define VL_PAUSE_FORK 1
# endif
#endif

namespace {

#if defined(VL_PAUSE_WIN32)
using VlPauseSock = SOCKET;
static const VlPauseSock VL_PAUSE_BAD_SOCK = INVALID_SOCKET;
#else
using VlPauseSock = int;
static const VlPauseSock VL_PAUSE_BAD_SOCK = -1;
#endif

static const char* const VL_PAUSE_GREETING = "SVSTUDIO_PAUSE 2\n";
static const int VL_PAUSE_REWIND_EXIT = 99;
static const size_t VL_PAUSE_MAX_REPLY = 60000;

// ---------------------------------------------------------------------------
// Pause state -- owned by the simulation thread; external threads only touch
// the atomics requesting a transition.  All fields are inherited by fork(),
// which is what makes the rewind snapshot chain self-describing.
// ---------------------------------------------------------------------------
struct Snapshot final {
    long long pid = 0;
    uint64_t time = 0;
};

enum BpKind : int { BP_TIME = 1, BP_EQ = 2, BP_NE = 3, BP_CHANGED = 4 };

struct Breakpoint final {
    int id = 0;
    int kind = BP_TIME;
    bool enabled = true;
    uint64_t time = 0;
    std::string name;
    std::string value;
    std::string last;
};

struct PauseState final {
    bool inited = false;
    bool enabled = false;
    bool paused = false;
    bool reverse = false;  // SVSTUDIO_PAUSE_REVERSE=1 + fork() available
    VlPauseSock listenFd = VL_PAUSE_BAD_SOCK;
    VlPauseSock clientFd = VL_PAUSE_BAD_SOCK;
    int port = 0;
    // Step budget: -1 => not stepping; >0 => remaining checkpoints before
    // pausing; 0 => pause at the next checkpoint.
    int64_t stepRemaining = -1;
    bool stopTimeSet = false;
    uint64_t stopTime = 0;
    std::string rx;

    // Reverse-debug / inspection state
#if defined(VL_PAUSE_FORK)
    pid_t childPid = 0;
#endif
    std::vector<Snapshot> history;  // frozen ancestors, oldest first
    std::vector<Breakpoint> bps;
    int nextBpId = 1;
    std::string lastBp;  // JSON of last hit breakpoint
    std::string lastBpKey;
    uint64_t checkpoints = 0;
    std::string stateDir;  // directory for rewind-target / breakpoint files
    bool loadedBps = false;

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
// String / JSON / file helpers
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

static std::string vlJsonEscape(const std::string& raw) {
    std::string out;
    out.reserve(raw.size() + 4);
    for (size_t i = 0; i < raw.size(); ++i) {
        const unsigned char c = static_cast<unsigned char>(raw[i]);
        if (c == '"' || c == '\\') {
            out.push_back('\\');
            out.push_back(static_cast<char>(c));
        } else if (c < 0x20) {
            char buf[8];
            std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned>(c));
            out += buf;
        } else {
            out.push_back(static_cast<char>(c));
        }
    }
    return out;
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

static bool vlWriteFileAtomic(const std::string& path, const std::string& text) {
    if (path.empty()) return false;
    const std::string tmp = path + ".tmp." + vlNum(static_cast<uint64_t>(vlPid()));
    FILE* fp = std::fopen(tmp.c_str(), "wb");
    if (!fp) return false;
    const size_t n = std::fwrite(text.data(), 1, text.size(), fp);
    std::fclose(fp);
    if (n != text.size()) return false;
#if defined(VL_PAUSE_WIN32)
    std::remove(path.c_str());
#endif
    return std::rename(tmp.c_str(), path.c_str()) == 0;
}

static bool vlReadFile(const std::string& path, std::string* out) {
    if (path.empty()) return false;
    FILE* fp = std::fopen(path.c_str(), "rb");
    if (!fp) return false;
    char buf[4096];
    out->clear();
    for (;;) {
        const size_t n = std::fread(buf, 1, sizeof(buf), fp);
        if (n) out->append(buf, n);
        if (n < sizeof(buf)) break;
    }
    std::fclose(fp);
    return true;
}

static std::string vlStateFilePath(const char* suffix) {
    const PauseState& s = s_state;
    std::string dir = s.stateDir;
    if (dir.empty()) {
        const char* envDir = std::getenv("SVSTUDIO_PAUSE_STATE_DIR");
        if (envDir && *envDir) dir = envDir;
    }
    if (dir.empty()) {
#if defined(VL_PAUSE_WIN32)
        const char* t = std::getenv("TEMP");
        dir = t ? t : ".";
#else
        dir = "/tmp";
#endif
    }
    while (!dir.empty() && (dir.back() == '/' || dir.back() == '\\')) dir.pop_back();
    return dir + "/svstudio_pause_" + vlNum(static_cast<uint64_t>(s.port)) + "." + suffix;
}

// ---------------------------------------------------------------------------
// Replies
// ---------------------------------------------------------------------------
static void vlReply(const std::string& text) {
    PauseState& s = s_state;
    if (!vlSockValid(s.clientFd)) return;
    std::string body = text;
    if (body.size() > VL_PAUSE_MAX_REPLY) body.resize(VL_PAUSE_MAX_REPLY);
    if (!vlSockSendAll(s.clientFd, body + "\n")) {
        // Peer vanished mid-reply; drop the connection.
        vlSockClose(s.clientFd);
        s.rx.clear();
    }
}

static std::string vlStateWord(const PauseState& s) { return s.paused ? "paused" : "running"; }

static uint64_t vlNow(const VerilatedContext* ctx) { return ctx ? ctx->time() : 0; }

static std::string vlStatusFields(const PauseState& s, VerilatedContext* ctx) {
    std::string out;
    out += "state=" + vlStateWord(s);
    out += " time=" + vlNum(vlNow(ctx));
    out += " step=" + vlNum(s.stepRemaining > 0 ? static_cast<uint64_t>(s.stepRemaining) : 0);
    out += " stop=" + (s.stopTimeSet ? vlNum(s.stopTime) : std::string("-1"));
    if (!s.lastBpKey.empty()) out += " bp=" + s.lastBpKey;
    return out;
}

static void vlCloseClient(PauseState& s) {
    vlSockClose(s.clientFd);
    s.rx.clear();
}

// ---------------------------------------------------------------------------
// VPI value & hierarchy inspection
// ---------------------------------------------------------------------------
struct VlSigValue final {
    std::string name;
    int width = 0;
    std::string format;
    std::string body;
    bool found = false;
    bool vpiAvailable = false;
};

#if defined(VM_PAUSE_VPI) && VM_PAUSE_VPI
struct VlNoFatalGuard final {
    VerilatedContext* ctxp;
    bool old;
    explicit VlNoFatalGuard(VerilatedContext* ctx)
        : ctxp(ctx)
        , old(ctx ? ctx->fatalOnVpiError() : false) {
        if (ctxp) ctxp->fatalOnVpiError(false);
    }
    ~VlNoFatalGuard() {
        if (ctxp) ctxp->fatalOnVpiError(old);
    }
};

// Resolve a name through VPI: exact name first, then "TOP.<sig>" and bare /
// unqualified names under every top-level scope (Verilator names the top scope
// after the top module, e.g. "pause_tb", not "TOP").
static vpiHandle vlVpiLookup(const std::string& name, std::string& used,
                             VerilatedContext* ctxp) {
    vpiHandle handle = vpi_handle_by_name(const_cast<PLI_BYTE8*>(name.c_str()), nullptr);
    if (handle) {
        used = name;
        return handle;
    }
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
                return handle;
            }
        }
    }
    return nullptr;
}
#endif  // VM_PAUSE_VPI

static VlSigValue vlReadSignal(const std::string& rawName, VerilatedContext* ctx) {
    VlSigValue out;
    const std::string name = vlTrim(rawName);
    if (name.empty()) return out;
#if defined(VM_PAUSE_VPI) && VM_PAUSE_VPI
    out.vpiAvailable = true;
    VlNoFatalGuard guard(ctx);
    std::string used;
    vpiHandle handle = vlVpiLookup(name, used, ctx);
    if (!handle) return out;
    out.name = used;
    out.found = true;
    out.width = static_cast<int>(vpi_get(vpiSize, handle));
    s_vpi_value value;
    std::memset(&value, 0, sizeof(value));
    value.format = vpiBinStrVal;
    vpi_get_value(handle, &value);
    if (value.value.str && value.value.str[0]) {
        out.body = value.value.str;
        out.format = "bin";
    } else {
        std::memset(&value, 0, sizeof(value));
        value.format = vpiStringVal;
        vpi_get_value(handle, &value);
        if (value.value.str) {
            out.body = vlPercentEncode(std::string(value.value.str));
            out.format = "str";
        }
    }
    if (out.body.empty()) out.found = false;
#else
    (void)ctx;
#endif
    return out;
}

static std::string vlSigJson(const VlSigValue& v, const std::string& fallbackName) {
    std::string out = "{\"name\":\"" + vlJsonEscape(v.found ? v.name : fallbackName)
                      + "\",\"width\":" + std::to_string(v.width)
                      + ",\"format\":\"" + vlJsonEscape(v.format) + "\"";
    if (v.format == "bin") {
        uint64_t val = 0;
        for (size_t i = 0; i < v.body.size(); ++i) {
            if (v.body[i] == '1') val = (val << 1) | 1ULL;
            else if (v.body[i] == '0') val <<= 1;
            else { val = 0; break; }  // x/z: no integer interpretation
        }
        out += ",\"bits\":\"" + vlJsonEscape(v.body) + "\",\"value\":" + vlNum(val);
    } else {
        out += ",\"text\":\"" + vlJsonEscape(v.body) + "\",\"value\":\""
               + vlJsonEscape(v.body) + "\"";
    }
    out += "}";
    return out;
}

static std::string vlScopeTypeName(const VerilatedScope* scopep) {
    if (!scopep) return "unknown";
    switch (scopep->type()) {
    case VerilatedScope::SCOPE_MODULE: return "module";
    case VerilatedScope::SCOPE_INTERFACE: return "interface";
    case VerilatedScope::SCOPE_PACKAGE: return "package";
    default: return "other";
    }
}

static std::string vlScopeTreeJson(VerilatedContext* ctx) {
    const VerilatedScopeNameMap* const namesp = ctx ? ctx->scopeNameMap() : nullptr;
    std::string out = "{\"scopes\":[";
    if (namesp) {
        bool first = true;
        for (const auto& it : *namesp) {
            const char* const namep = it.first;
            if (!namep) continue;
            const std::string name(namep);
            const std::string parent = name.find('.') != std::string::npos
                                           ? name.substr(0, name.rfind('.'))
                                           : "";
            const VerilatedScope* const scopep = it.second;
            const size_t nvars = scopep && scopep->varsp() ? scopep->varsp()->size() : 0;
            if (!first) out += ",";
            first = false;
            out += "{\"name\":\"" + vlJsonEscape(name) + "\",\"parent\":\""
                   + vlJsonEscape(parent) + "\",\"defname\":\""
                   + vlJsonEscape(scopep ? (scopep->defname() ? scopep->defname() : "") : "")
                   + "\",\"type\":\"" + vlScopeTypeName(scopep)
                   + "\",\"vars\":" + std::to_string(nvars) + "}";
        }
    }
    out += "]}";
    return out;
}

static std::string vlVarsJson(const std::string& scopeArg, VerilatedContext* ctx) {
    const VerilatedScopeNameMap* const namesp = ctx ? ctx->scopeNameMap() : nullptr;
    if (!namesp) return "{\"scope\":\"" + vlJsonEscape(scopeArg) + "\",\"vars\":[]}";
    std::string scopeName = vlTrim(scopeArg);
    const VerilatedScope* scopep = nullptr;
    auto it = namesp->find(scopeName.c_str());
    if (it != namesp->end()) {
        scopep = it->second;
    } else {
        for (const auto& entry : *namesp) {
            if (entry.first && std::strstr(entry.first, scopeName.c_str())) {
                scopep = entry.second;
                scopeName = entry.first;
                break;
            }
        }
    }
    if (!scopep) return "";  // not found
    std::string out = "{\"scope\":\"" + vlJsonEscape(scopeName) + "\",\"vars\":[";
    const VerilatedVarNameMap* const varsp = scopep->varsp();
    bool first = true;
    size_t count = 0;
    if (varsp) {
        for (const auto& v : *varsp) {
            if (!v.first) continue;
            const std::string full = scopeName + "." + v.first;
            VlSigValue sig = vlReadSignal(full, ctx);
            if (!sig.found) {
                sig.name = full;
                sig.format = "unknown";
            }
            if (!first) out += ",";
            first = false;
            out += vlSigJson(sig, full);
            if (++count >= 160) break;
        }
    }
    out += "]}";
    return out;
}

static std::string vlStackJson(const std::string& focus, VerilatedContext* ctx) {
    std::string out = "{\"time\":" + vlNum(vlNow(ctx))
                      + ",\"checkpoints\":" + vlNum(s_state.checkpoints)
                      + ",\"depth\":" + std::to_string(s_state.history.size())
                      + ",\"bp\":" + (s_state.lastBp.empty() ? "null" : s_state.lastBp)
                      + ",\"chain\":[";
    // HDL instance call chain: root scope -> ... -> scope owning focus/bp.
    std::string target = vlTrim(focus);
    if (target.empty() && !s_state.lastBp.empty()) {
        const size_t p = s_state.lastBp.find("\"name\":\"");
        if (p != std::string::npos) {
            const size_t b = p + 8;
            const size_t e = s_state.lastBp.find('"', b);
            if (e != std::string::npos) target = s_state.lastBp.substr(b, e - b);
        }
    }
    const VerilatedScopeNameMap* const namesp = ctx ? ctx->scopeNameMap() : nullptr;
    std::vector<std::string> chain;
    if (namesp) {
        if (!target.empty()) {
            std::string key = target;
            if (key.compare(0, 4, "TOP.") == 0) key = key.substr(4);
            for (;;) {
                auto it = namesp->find(key.c_str());
                if (it != namesp->end()) {
                    chain.push_back(key);
                } else if (chain.empty()) {
                    // Signal name -> its enclosing scope.
                    const size_t dot = key.rfind('.');
                    if (dot != std::string::npos) key = key.substr(0, dot);
                    else break;
                    continue;
                }
                const size_t dot = key.rfind('.');
                if (dot == std::string::npos) break;
                key = key.substr(0, dot);
            }
        }
        if (chain.empty()) {
            for (const auto& it : *namesp) {
                if (it.first && !std::strchr(it.first, '.')) {
                    chain.push_back(it.first);
                    break;
                }
            }
        }
    }
    for (size_t i = chain.size(); i > 0; --i) {
        const std::string& name = chain[i - 1];
        auto it = namesp->find(name.c_str());
        const VerilatedScope* const scopep = it != namesp->end() ? it->second : nullptr;
        if (i != chain.size()) out += ",";
        out += "{\"scope\":\"" + vlJsonEscape(name) + "\",\"defname\":\""
               + vlJsonEscape(scopep ? (scopep->defname() ? scopep->defname() : "") : "")
               + "\",\"type\":\"" + vlScopeTypeName(scopep) + "\",\"vars\":"
               + std::to_string(scopep && scopep->varsp() ? scopep->varsp()->size() : 0)
               + "}";
    }
    out += "]}";
    return out;
}

// ---------------------------------------------------------------------------
// Breakpoints
// ---------------------------------------------------------------------------
static std::string vlBpKindName(int kind) {
    switch (kind) {
    case BP_TIME: return "time";
    case BP_EQ: return "eq";
    case BP_NE: return "ne";
    case BP_CHANGED: return "changed";
    default: return "?";
    }
}

static std::string vlBpsJson() {
    std::string out = "{\"breakpoints\":[";
    for (size_t i = 0; i < s_state.bps.size(); ++i) {
        const Breakpoint& b = s_state.bps[i];
        if (i) out += ",";
        out += "{\"id\":" + std::to_string(b.id) + ",\"kind\":\""
               + vlBpKindName(b.kind) + "\",\"enabled\":" + (b.enabled ? "true" : "false");
        if (b.kind == BP_TIME) out += ",\"time\":" + vlNum(b.time);
        else out += ",\"name\":\"" + vlJsonEscape(b.name)
                    + "\",\"value\":\"" + vlJsonEscape(b.value) + "\"";
        out += "}";
    }
    out += "]}";
    return out;
}

static void vlSaveBps() {
    std::string text;
    for (const Breakpoint& b : s_state.bps) {
        text += std::to_string(b.id) + "|" + std::to_string(b.kind) + "|"
                + (b.enabled ? "1" : "0") + "|" + vlNum(b.time) + "|"
                + b.name + "|" + b.value + "\n";
    }
    vlWriteFileAtomic(vlStateFilePath("bps"), text);
}

static void vlLoadBps() {
    std::string text;
    if (!vlReadFile(vlStateFilePath("bps"), &text)) return;
    s_state.bps.clear();
    size_t pos = 0;
    while (pos < text.size()) {
        const size_t nl = text.find('\n', pos);
        std::string line = text.substr(pos, nl == std::string::npos ? std::string::npos : nl - pos);
        pos = (nl == std::string::npos) ? text.size() : nl + 1;
        if (line.empty()) continue;
        Breakpoint b;
        size_t p1 = line.find('|');
        if (p1 == std::string::npos) continue;
        size_t p2 = line.find('|', p1 + 1);
        size_t p3 = line.find('|', p2 + 1);
        size_t p4 = line.find('|', p3 + 1);
        size_t p5 = line.find('|', p4 + 1);
        if (p2 == std::string::npos || p3 == std::string::npos || p4 == std::string::npos
            || p5 == std::string::npos)
            continue;
        b.id = std::atoi(line.substr(0, p1).c_str());
        b.kind = std::atoi(line.substr(p1 + 1, p2 - p1 - 1).c_str());
        b.enabled = line.substr(p2 + 1, p3 - p2 - 1) == "1";
        vlParseU64(line.substr(p3 + 1, p4 - p3 - 1), &b.time);
        b.name = line.substr(p4 + 1, p5 - p4 - 1);
        b.value = line.substr(p5 + 1);
        b.last = "";
        s_state.bps.push_back(b);
        if (b.id >= s_state.nextBpId) s_state.nextBpId = b.id + 1;
    }
    s_state.loadedBps = true;
}

static std::string vlNormBits(const std::string& raw) {
    size_t b = 0;
    while (b + 1 < raw.size() && raw[b] == '0') ++b;
    return raw.substr(b);
}

static bool vlBitsMatch(const std::string& got, const std::string& want) {
    const std::string g = vlNormBits(got);
    const std::string w = vlNormBits(want);
    if (g == w) return true;
    // Accept decimal / hex expectation for pure 2-state values.
    if (g.find_first_not_of("01") == std::string::npos) {
        char* endp = nullptr;
        errno = 0;
        const unsigned long long exp = std::strtoull(want.c_str(), &endp, 0);
        if (errno == 0 && endp && *endp == '\0') {
            unsigned long long val = 0;
            for (char c : g) val = (val << 1) | (c == '1' ? 1ULL : 0ULL);
            return val == exp;
        }
    }
    return false;
}

// Evaluate all breakpoints at a settled HDL boundary.  Returns true on hit.
static bool vlCheckBreakpoints(VerilatedContext* ctx) {
    PauseState& s = s_state;
    const uint64_t now = vlNow(ctx);
    for (Breakpoint& b : s.bps) {
        if (!b.enabled) continue;
        bool hit = false;
        std::string obs;
        if (b.kind == BP_TIME) {
            hit = (now == b.time);
            obs = vlNum(now);
        } else {
#if defined(VM_PAUSE_VPI) && VM_PAUSE_VPI
            VlSigValue sig = vlReadSignal(b.name, ctx);
            if (!sig.found) continue;
            obs = sig.body;
            if (b.kind == BP_EQ) hit = vlBitsMatch(sig.body, b.value);
            else if (b.kind == BP_NE) hit = !vlBitsMatch(sig.body, b.value);
            else if (b.kind == BP_CHANGED) hit = (!b.last.empty() && b.last != sig.body);
            b.last = sig.body;
#else
            continue;
#endif
        }
        if (hit) {
            const std::string key = std::to_string(b.id) + "@" + vlNum(now);
            if (s.lastBpKey == key) continue;  // do not re-trigger on the same boundary
            s.lastBpKey = key;
            s.lastBp = "{\"id\":" + std::to_string(b.id) + ",\"kind\":\""
                       + vlBpKindName(b.kind) + "\",\"name\":\""
                       + vlJsonEscape(b.name) + "\",\"time\":" + vlNum(now)
                       + ",\"value\":\"" + vlJsonEscape(obs) + "\"}";
            return true;
        }
    }
    return false;
}

// ---------------------------------------------------------------------------
// Reverse execution: fork-based snapshot chain (POSIX / Cygwin)
// ---------------------------------------------------------------------------
static bool vlForkForward(VerilatedContext* ctx);

#if defined(VL_PAUSE_FORK)
static void vlWriteRewindTarget(uint64_t target, const std::string& cmd) {
    vlWriteFileAtomic(vlStateFilePath("rewind"),
                      "target=" + vlNum(target) + "\ncmd=" + cmd + "\n");
}

static bool vlReadRewindTarget(uint64_t* target, std::string* cmd) {
    std::string text;
    if (!vlReadFile(vlStateFilePath("rewind"), &text)) return false;
    size_t pos = 0;
    bool gotTarget = false;
    while (pos < text.size()) {
        const size_t nl = text.find('\n', pos);
        const std::string line = text.substr(
            pos, nl == std::string::npos ? std::string::npos : nl - pos);
        pos = (nl == std::string::npos) ? text.size() : nl + 1;
        if (line.compare(0, 7, "target=") == 0) {
            gotTarget = vlParseU64(line.substr(7), target);
        } else if (line.compare(0, 4, "cmd=") == 0) {
            *cmd = line.substr(4);
        }
    }
    return gotTarget;
}

// Called in the frozen parent after fork() while its child runs the model.
// Returns only when the child has finished or has been unwound by a rewind;
// on child exit this function terminates the parent process (so the parent
// never re-enters the model's eval loop).
static void vlWaitChild(VerilatedContext* ctx) {
    PauseState& s = s_state;
    for (;;) {
        int status = 0;
        pid_t r;
        do {
            r = ::waitpid(s.childPid, &status, 0);
        } while (r < 0 && errno == EINTR);
        if (r < 0) return;
        s.childPid = 0;
        if (WIFEXITED(status) && WEXITSTATUS(status) == VL_PAUSE_REWIND_EXIT) {
            uint64_t target = 0;
            std::string cmd;
            if (!vlReadRewindTarget(&target, &cmd)) ::_exit(VL_PAUSE_REWIND_EXIT);
            const uint64_t now = vlNow(ctx);
            if (now > target) {
                // Not far enough back: cascade the rewind to our own parent.
                ::_exit(VL_PAUSE_REWIND_EXIT);
            }
            // This frozen snapshot is the new active process at time <= target.
            std::remove(vlStateFilePath("rewind").c_str());
            if (!s.loadedBps) vlLoadBps();
            while (!s.history.empty() && s.history.back().time > now) s.history.pop_back();
            if (!s.history.empty()) {
                s.history.back().pid = vlPid();
                s.history.back().time = now;
            }
            s.lastBpKey.clear();
            vlReply("OK rewinding to=" + vlNum(target) + " " + vlStatusFields(s, ctx));
            if (target > now) {
                s.stopTimeSet = true;
                s.stopTime = target;
                s.stepRemaining = -1;
                s.paused = false;
                // Fork a fresh child to replay from this snapshot to target.
                (void)vlForkForward(ctx);
            } else {
                s.paused = true;
            }
            return;
        }
        // Normal child exit (including $finish): propagate its exit status.
        const int code = WIFEXITED(status) ? WEXITSTATUS(status)
                                           : (WIFSIGNALED(status) ? 128 + WTERMSIG(status) : 1);
        ::_exit(code);
    }
}
#endif

// Fork a child to execute forward commands.  In the parent, blocks until the
// child finishes or is unwound, then returns to command service.  Returns true
// in the parent (caller must not return to the eval loop), false in the child
// or when not in reverse mode.
static bool vlForkForward(VerilatedContext* ctx) {
#if defined(VL_PAUSE_FORK)
    PauseState& s = s_state;
    if (!s.reverse) return false;
    const uint64_t now = vlNow(ctx);
    if (s.history.empty()) s.history.push_back({vlPid(), now});
    s.history.back().pid = vlPid();
    s.history.back().time = now;
    const pid_t child = ::fork();
    if (child < 0) {
        std::fprintf(stderr, "%%Warning: SVStudio pause API: fork failed (%s); "
                             "reverse debug unavailable\n", std::strerror(errno));
        s.reverse = false;
        return false;
    }
    if (child == 0) {
        // Child: inherit the control socket and all HDL state, continue running.
        s.childPid = 0;
        s.history.push_back({vlPid(), now});
        s.paused = false;
        s.loadedBps = false;
        return false;
    }
    // Parent: stay frozen at this exact HDL boundary.
    s.childPid = child;
    s.paused = true;
    vlWaitChild(ctx);
    return true;
#else
    (void)ctx;
    return false;
#endif
}

static std::string vlRewindTo(uint64_t target, const std::string& cmd,
                              VerilatedContext* ctx) {
#if defined(VL_PAUSE_FORK)
    PauseState& s = s_state;
    if (!s.reverse) return "ERR reverse_unavailable reverse debug requires SVSTUDIO_PAUSE_REVERSE=1";
    const uint64_t now = vlNow(ctx);
    if (target >= now) return "ERR bad_arg rewind target must be in the past";
    // Unwind to the nearest frozen ancestor (the active process exits with the
    // rewind code; each ancestor cascades until time <= target is reached).
    vlWriteRewindTarget(target, cmd);
    ::_exit(VL_PAUSE_REWIND_EXIT);
#else
    (void)target; (void)cmd; (void)ctx;
    return "ERR reverse_unavailable fork() not supported on this platform";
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

static std::string vlBreakpointCommand(const std::string& arg) {
    PauseState& s = s_state;
    std::string a = vlTrim(arg);
    const size_t sp = a.find_first_of(" \t");
    const std::string op = vlUpper(a.substr(0, sp));
    const std::string rest = (sp == std::string::npos) ? "" : vlTrim(a.substr(sp + 1));
    if (op == "LIST") return "OK " + vlBpsJson();
    if (op == "CLEAR" || op == "DEL" || op == "DELETE" || op == "REMOVE") {
        if (op == "CLEAR" || rest.empty()) {
            s.bps.clear();
            vlSaveBps();
            return "OK " + vlBpsJson();
        }
        const int id = std::atoi(rest.c_str());
        for (size_t i = 0; i < s.bps.size(); ++i) {
            if (s.bps[i].id == id) {
                s.bps.erase(s.bps.begin() + static_cast<ptrdiff_t>(i));
                vlSaveBps();
                return "OK " + vlBpsJson();
            }
        }
        return "ERR bad_arg unknown breakpoint id " + rest;
    }
    if (op != "SET" && op != "ADD") return "ERR bad_arg BP takes SET|DEL|CLEAR|LIST";
    // BP SET time <ticks>
    // BP SET <signal> eq <bits> | ne <bits> | changed
    const size_t p1 = rest.find_first_of(" \t");
    if (p1 == std::string::npos) return "ERR bad_arg BP SET needs arguments";
    const std::string first = rest.substr(0, p1);
    const std::string tail = vlTrim(rest.substr(p1 + 1));
    Breakpoint b;
    b.id = s.nextBpId++;
    if (vlUpper(first) == "TIME") {
        if (!vlParseU64(tail, &b.time)) return "ERR bad_arg BP time needs a tick count";
        b.kind = BP_TIME;
        b.name = "time";
    } else {
        const size_t p2 = tail.find_first_of(" \t");
        const std::string cond = vlUpper(tail.substr(0, p2));
        b.name = first;
        if (cond == "CHANGED") {
            b.kind = BP_CHANGED;
        } else if (cond == "EQ" || cond == "==" || cond == "NE" || cond == "!=") {
            b.kind = (cond == "EQ" || cond == "==") ? BP_EQ : BP_NE;
            b.value = (p2 == std::string::npos) ? "" : vlTrim(tail.substr(p2 + 1));
            if (b.value.empty()) return "ERR bad_arg BP value required";
        } else {
            return "ERR bad_arg BP condition must be eq|ne|changed (or 'BP SET time <t>')";
        }
    }
    s.bps.push_back(b);
    vlSaveBps();
    return "OK " + vlBpsJson();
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
        out += " reverse=" + std::string(s.reverse ? "1" : "0");
        out += " bp=" + std::to_string(s.bps.size());
        out += " snapshots=" + std::to_string(s.history.size());
        out += " port=" + std::to_string(s.port);
        out += " pid=" + std::to_string(vlPid());
        out += " protocol=2";
        vlReply(out);
    } else if (CMD == "PAUSE") {
        s.paused = true;
        s.stepRemaining = -1;
        s.stopTimeSet = false;
        vlReply("OK " + vlStatusFields(s, ctx));
    } else if (CMD == "RESUME" || CMD == "CONTINUE") {
        if (vlForkForward(ctx)) return;  // parent stays frozen in waitpid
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
        if (vlForkForward(ctx)) return;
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
        if (CMD == "STEPTIME") target = vlNow(ctx) + v;
        const uint64_t now = vlNow(ctx);
        if (target <= now) {
            vlReply("OK " + vlStatusFields(s, ctx));
            return;
        }
        if (vlForkForward(ctx)) return;
        s.paused = false;
        s.stepRemaining = -1;
        s.stopTimeSet = true;
        s.stopTime = target;
        vlReply("OK " + vlStatusFields(s, ctx));
    } else if (CMD == "PREV" || CMD == "BACK" || CMD == "STEPBACK") {
        uint64_t n = 1;
        if (!arg.empty() && !vlParseU64(arg, &n)) {
            vlReply("ERR bad_arg BACK takes a positive count");
            return;
        }
        if (n == 0) {
            vlReply("ERR bad_arg BACK count must be >= 1");
            return;
        }
        if (!s.reverse) {
            vlReply("ERR reverse_unavailable start with SVSTUDIO_PAUSE_REVERSE=1");
            return;
        }
        // Collect distinct time-slot boundaries from the snapshot chain.
        std::vector<uint64_t> times;
        for (const Snapshot& snap : s.history) {
            if (times.empty() || times.back() != snap.time) times.push_back(snap.time);
        }
        const uint64_t now = vlNow(ctx);
        if (times.empty() || times.back() != now) times.push_back(now);
        const uint64_t target = (n >= times.size())
                                    ? times.front()
                                    : times[times.size() - 1 - static_cast<size_t>(n)];
        vlReply(vlRewindTo(target, line, ctx));  // normally does not return
    } else if (CMD == "REWIND" || CMD == "RUNBACK" || CMD == "GOTO") {
        uint64_t target = 0;
        if (!vlParseU64(arg, &target)) {
            vlReply("ERR bad_arg REWIND takes an absolute tick count");
            return;
        }
        vlReply(vlRewindTo(target, line, ctx));  // normally does not return
    } else if (CMD == "TREE") {
        vlReply("OK " + vlScopeTreeJson(ctx));
    } else if (CMD == "VARS") {
        if (arg.empty()) {
            vlReply("ERR bad_arg VARS takes a scope name");
            return;
        }
        const std::string out = vlVarsJson(arg, ctx);
        if (out.empty()) vlReply("ERR signal_not_found scope " + arg);
        else vlReply("OK " + out);
    } else if (CMD == "STACK") {
        vlReply("OK " + vlStackJson(arg, ctx));
    } else if (CMD == "BP" || CMD == "BREAKPOINT") {
        vlReply(vlBreakpointCommand(arg));
    } else if (CMD == "GET") {
#if defined(VM_PAUSE_VPI) && VM_PAUSE_VPI
        VlSigValue sig = vlReadSignal(arg, ctx);
        if (!sig.found) {
            if (!sig.vpiAvailable) vlReply("ERR vpi_unavailable (model not verilated with --vpi)");
            else vlReply("ERR signal_not_found " + arg);
        } else {
            std::string out = "OK name=" + sig.name;
            out += " width=" + std::to_string(sig.width);
            out += " format=" + sig.format;
            out += " value=" + sig.body;
            vlReply(out);
        }
#else
        vlReply("ERR vpi_unavailable (model not verilated with --vpi)");
#endif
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
        const VlPauseSock c = ::accept(s.listenFd, nullptr, nullptr);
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
            if (vlForkForward(ctx)) return;  // parent frozen; child resumed
            s.paused = false;
            s.stepRemaining = -1;
            s.stopTimeSet = false;
            return;
        }
        const int64_t sr = s.stepReq.exchange(-1);
        if (sr > 0) {
            if (vlForkForward(ctx)) return;
            s.paused = false;
            s.stepRemaining = sr;
            s.stopTimeSet = false;
            return;
        }
        if (s.runToSet.exchange(false)) {
            const uint64_t t = s.runToReq.load();
            const uint64_t now = vlNow(ctx);
            if (t > now) {
                if (vlForkForward(ctx)) return;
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
        // Put auxiliary state files (breakpoints / rewind target) alongside
        // the portfile, never in the current working directory of the model.
        std::string pf(portFile);
        const size_t slash = pf.find_last_of("/\\");
        s.stateDir = (slash == std::string::npos) ? "." : pf.substr(0, slash);
    }
    const char* const startPaused = std::getenv("SVSTUDIO_PAUSE_START_PAUSED");
    if (startPaused && startPaused[0] == '1') s.paused = true;
    const char* const reverseEnv = std::getenv("SVSTUDIO_PAUSE_REVERSE");
#if defined(VL_PAUSE_FORK)
    if (reverseEnv && reverseEnv[0] == '1') {
        s.reverse = true;
        s.history.push_back({vlPid(), 0});
        vlLoadBps();
    }
#else
    (void)reverseEnv;
#endif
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

bool reverseAvailable() {
#if defined(VL_PAUSE_FORK)
    return true;
#else
    return false;
#endif
}

void back(uint64_t steps) { step(steps); }

void rewind(uint64_t time) { runTo(time); }

void breakpointTime(uint64_t time) {
    Breakpoint b;
    b.id = s_state.nextBpId++;
    b.kind = BP_TIME;
    b.name = "time";
    b.time = time;
    s_state.bps.push_back(b);
    vlSaveBps();
}

void breakpointSignal(const char* namep, const char* valuep) {
    if (!namep || !*namep) return;
    Breakpoint b;
    b.id = s_state.nextBpId++;
    b.kind = valuep && *valuep ? BP_EQ : BP_CHANGED;
    b.name = namep;
    b.value = valuep ? valuep : "";
    s_state.bps.push_back(b);
    vlSaveBps();
}

void clearBreakpoints() {
    s_state.bps.clear();
    vlSaveBps();
}

void stop() { s_state.stopReq.store(true); }

void checkpoint(VerilatedContext* contextp) {
    PauseState& s = s_state;
    if (VL_UNLIKELY(!s.inited)) vlInitService(s);
    if (VL_LIKELY(!s.enabled)) return;
    VerilatedContext* const ctx = contextp ? contextp : Verilated::threadContextp();
    const uint64_t now = vlNow(ctx);
    ++s.checkpoints;
    if (!s.history.empty()) {
        s.history.back().pid = vlPid();
        s.history.back().time = now;
    }

    // In-process asynchronous requests (other threads of this process).
    if (VL_UNLIKELY(s.stopReq.exchange(false))) {
        vlStopService(s);
        return;
    }
    if (VL_UNLIKELY(s.pauseReq.exchange(false))) s.paused = true;
    if (VL_UNLIKELY(s.resumeReq.exchange(false))) {
        if (vlForkForward(ctx)) return;
        s.paused = false;
        s.stepRemaining = -1;
        s.stopTimeSet = false;
    }
    const int64_t sr = s.stepReq.exchange(-1);
    if (sr > 0) {
        if (vlForkForward(ctx)) return;
        s.paused = false;
        s.stepRemaining = sr;
        s.stopTimeSet = false;
    }
    if (VL_UNLIKELY(s.runToSet.exchange(false))) {
        const uint64_t t = s.runToReq.load();
        if (t > now) {
            if (vlForkForward(ctx)) return;
            s.paused = false;
            s.stepRemaining = -1;
            s.stopTimeSet = true;
            s.stopTime = t;
        }
    }

    // Stop conditions for this boundary.
    if (!s.paused) {
        if (s.stopTimeSet && now >= s.stopTime) {
            s.stopTimeSet = false;
            s.paused = true;
        } else if (s.stepRemaining > 0) {
            --s.stepRemaining;
            if (s.stepRemaining == 0) s.paused = true;
        }
        if (!s.paused && !s.bps.empty() && vlCheckBreakpoints(ctx)) s.paused = true;
    }

    // Serve pending control commands (non-blocking) before parking.
    if (!s.paused) vlServiceSockets(s, ctx, 0);
    if (s.paused) vlPausedLoop(s, ctx);
}

}  // namespace VerilatedPause
