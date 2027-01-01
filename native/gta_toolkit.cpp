// gta_toolkit - standalone in-process debug/automation toolkit for GTA San Andreas
// (sa_modern x86-64 first). It attaches a small TCP JSON-line server and runs every
// request on the game's own window thread via a window-subclass message. No keyboard
// or mouse emulation is used: commands call the game's script VM and memory directly.
#define WIN32_LEAN_AND_MEAN
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>

#include <algorithm>
#include <cstdarg>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <map>
#include <mutex>
#include <condition_variable>
#include <sstream>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

namespace {

constexpr UINT WM_TOOLKIT_RUN = WM_APP + 0x51;
constexpr int kDefaultPort = 56565;
constexpr const char* kVersion = "0.1.0";

HMODULE g_hSelf = nullptr;
std::wstring g_dllDir;
std::wstring g_exeDir;
std::string g_logPath;
std::mutex g_logMx;
std::string g_symbolSha;

std::unordered_map<std::string, uintptr_t> g_symbols;
std::unordered_map<std::string, int> g_classSize;
std::unordered_map<std::string, std::unordered_map<std::string, int>> g_fields;
std::unordered_map<std::string, std::vector<std::pair<std::string, int>>> g_bases;
std::vector<std::string> g_symbolFiles;
std::string g_layoutFile;

uintptr_t g_headerBase = 0x140000000ull;
HWND g_gameHwnd = nullptr;
bool g_keepForeground = true;
bool g_winTargetSet = false;
int g_winTargetX = 0, g_winTargetY = 0, g_winTargetW = 0, g_winTargetH = 0;
uint32_t g_winTargetLast = 0;
bool g_winTargetApplying = false;

WNDPROC g_origWndProc = nullptr;
std::mutex g_pendingMx;
std::condition_variable g_pendingCv;
struct Pending {
    std::string request;
    std::string response;
    bool done = false;
};
Pending* g_pending = nullptr;

struct Vec3 { float x, y, z; };
struct EntryExitInfo {
    int index = 0;
    std::string title;
    float x = 0, y = 0, z = 0;
    float rectL = 0, rectT = 0, rectR = 0, rectB = 0;
    float prot = 0;
    float spawnX = 0, spawnY = 0, spawnZ = 0, spawnRot = 0;
    uint16_t flags = 0;
    uint8_t area = 0, openTime = 0, shutTime = 0;
    bool linked = false;
};
struct MarkerSpec { uint64_t id; Vec3 pos; float size; uint8_t r, g, b, a; uint16_t period; float pulse; int16_t rot; bool collision; };
std::vector<MarkerSpec> g_markers;
constexpr UINT_PTR kMarkerTimerId = 0x715A;

void Log(const char* fmt, ...) {
    std::lock_guard<std::mutex> lock(g_logMx);
    FILE* f = nullptr;
    if (!g_logPath.empty()) {
        if (fopen_s(&f, g_logPath.c_str(), "a") != 0) f = nullptr;
    }
    char buf[4096];
    SYSTEMTIME st;
    GetLocalTime(&st);
    int n = snprintf(buf, sizeof(buf), "[%04d-%02d-%02d %02d:%02d:%02d] ", st.wYear, st.wMonth, st.wDay, st.wHour, st.wMinute, st.wSecond);
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf + n, sizeof(buf) - (size_t)n, fmt, ap);
    va_end(ap);
    if (f) {
        fputs(buf, f);
        fputc('\n', f);
        fclose(f);
    }
    OutputDebugStringA(buf);
}

std::wstring Utf8ToWide(const std::string& s) {
    if (s.empty()) return {};
    int n = MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), nullptr, 0);
    std::wstring w((size_t)n, L'\0');
    MultiByteToWideChar(CP_UTF8, 0, s.c_str(), (int)s.size(), w.data(), n);
    return w;
}

std::string WideToUtf8(const std::wstring& w) {
    if (w.empty()) return {};
    int n = WideCharToMultiByte(CP_UTF8, 0, w.c_str(), (int)w.size(), nullptr, 0, nullptr, nullptr);
    std::string s((size_t)n, '\0');
    WideCharToMultiByte(CP_UTF8, 0, w.c_str(), (int)w.size(), s.data(), n, nullptr, nullptr);
    return s;
}

std::wstring GetEnvW(const wchar_t* name) {
    DWORD n = GetEnvironmentVariableW(name, nullptr, 0);
    if (!n) return {};
    std::wstring v(n, L'\0');
    DWORD got = GetEnvironmentVariableW(name, v.data(), n);
    v.resize(got);
    return v;
}

std::string GetEnvA(const char* name) {
    return WideToUtf8(GetEnvW(Utf8ToWide(name).c_str()));
}

bool FileExists(const std::wstring& path) {
    return !path.empty() && GetFileAttributesW(path.c_str()) != INVALID_FILE_ATTRIBUTES;
}

std::string ReadFileText(const std::wstring& path) {
    FILE* f = nullptr;
    if (_wfopen_s(&f, path.c_str(), L"rb") != 0 || !f) return {};
    fseek(f, 0, SEEK_END);
    long len = ftell(f);
    if (len < 0) len = 0;
    fseek(f, 0, SEEK_SET);
    std::string out((size_t)len, '\0');
    if (len) fread(out.data(), 1, (size_t)len, f);
    fclose(f);
    return out;
}

std::wstring JoinPath(const std::wstring& dir, const std::wstring& name) {
    if (dir.empty()) return name;
    if (dir.back() == L'\\' || dir.back() == L'/') return dir + name;
    return dir + L"\\" + name;
}

std::string Trim(std::string s) {
    size_t a = 0, b = s.size();
    while (a < b && (s[a] == ' ' || s[a] == '\t' || s[a] == '\r' || s[a] == '\n')) ++a;
    while (b > a && (s[b - 1] == ' ' || s[b - 1] == '\t' || s[b - 1] == '\r' || s[b - 1] == '\n')) --b;
    return s.substr(a, b - a);
}

bool ParseHex(const std::string& s, uint64_t& out) {
    if (s.empty()) return false;
    uint64_t v = 0;
    for (char c : s) {
        int d;
        if (c >= '0' && c <= '9') d = c - '0';
        else if (c >= 'a' && c <= 'f') d = c - 'a' + 10;
        else if (c >= 'A' && c <= 'F') d = c - 'A' + 10;
        else return false;
        v = (v << 4) | (uint64_t)d;
    }
    out = v;
    return true;
}

std::string JsonEscape(const std::string& s) {
    std::string out;
    for (unsigned char c : s) {
        switch (c) {
            case '\\': out += "\\\\"; break;
            case '"': out += "\\\""; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20 || c >= 0x7F) {
                    char buf[8];
                    snprintf(buf, sizeof(buf), "\\u%04x", c);
                    out += buf;
                } else out += (char)c;
        }
    }
    return out;
}

std::string JsonStr(const std::string& s) { return "\"" + JsonEscape(s) + "\""; }

std::string JsonNum(double v) {
    if (v != v || v > 1e300 || v < -1e300) return "null";
    char buf[64];
    if (v == (double)(long long)v && v >= -9007199254740992.0 && v <= 9007199254740992.0)
        snprintf(buf, sizeof(buf), "%lld", (long long)v);
    else
        snprintf(buf, sizeof(buf), "%.6g", v);
    return buf;
}

void ParseHeaderBase(const std::string& line) {
    size_t p = line.find("base");
    if (p == std::string::npos) return;
    p = line.find("0x", p);
    if (p == std::string::npos) p = line.find("0X", p);
    if (p == std::string::npos) return;
    std::string tok;
    for (size_t i = p + 2; i < line.size(); ++i) {
        char c = line[i];
        if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')) tok += c;
        else break;
    }
    uint64_t v = 0;
    if (!tok.empty() && ParseHex(tok, v)) g_headerBase = (uintptr_t)v;
}

void ParseHeaderSha(const std::string& line) {
    size_t p = line.find("sha256");
    if (p == std::string::npos) return;
    p += 6;
    while (p < line.size() && (line[p] == ' ' || line[p] == '=' || line[p] == ':')) ++p;
    std::string sha;
    for (size_t i = p; i < line.size(); ++i) {
        char c = line[i];
        if ((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F')) sha += c;
        else break;
    }
    if (sha.size() == 64) {
        for (char& c : sha) if (c >= 'A' && c <= 'F') c = (char)(c - 'A' + 'a');
        g_symbolSha = sha;
    }
}

void LoadSymbolsFile(const std::wstring& path, bool mainFile) {
    if (!FileExists(path)) return;
    std::string text = ReadFileText(path);
    bool first = true;
    size_t start = 0;
    int count = 0;
    while (start <= text.size()) {
        size_t end = text.find('\n', start);
        if (end == std::string::npos) end = text.size();
        std::string line = text.substr(start, end - start);
        if (!line.empty() && line.back() == '\r') line.pop_back();
        start = end + 1;
        if (line.empty()) continue;
        if (line[0] == '#') {
            if (first && mainFile) {
                ParseHeaderBase(line);
                ParseHeaderSha(line);
            }
            continue;
        }
        first = false;
        size_t sp = line.find_first_of(" \t");
        if (sp == std::string::npos) continue;
        std::string addrText = line.substr(0, sp);
        uint64_t addr = 0;
        if (!ParseHex(addrText, addr)) continue;
        size_t ns = line.find_first_not_of(" \t", sp);
        if (ns == std::string::npos) continue;
        size_t ne = line.find_first_of(" \t", ns);
        std::string name = line.substr(ns, ne == std::string::npos ? std::string::npos : ne - ns);
        auto it = g_symbols.find(name);
        if (it == g_symbols.end()) {
            g_symbols[name] = (uintptr_t)addr;
            ++count;
        }
        // optional readable alias after a tab or more whitespace
        size_t aliasStart = ne == std::string::npos ? std::string::npos : line.find_first_not_of(" \t", ne);
        if (aliasStart != std::string::npos) {
            std::string alias = Trim(line.substr(aliasStart));
            if (!alias.empty() && alias.find(' ') == std::string::npos) {
                if (g_symbols.find(alias) == g_symbols.end()) {
                    g_symbols[alias] = (uintptr_t)addr;
                    ++count;
                }
            }
        }
    }
    g_symbolFiles.push_back(WideToUtf8(path));
    Log("symbols: %s (%d names)", WideToUtf8(path).c_str(), count);
}

void LoadLayoutsFile(const std::wstring& path) {
    if (!FileExists(path)) return;
    std::string text = ReadFileText(path);
    size_t start = 0;
    int classes = 0, fields = 0, bases = 0;
    while (start <= text.size()) {
        size_t end = text.find('\n', start);
        if (end == std::string::npos) end = text.size();
        std::string line = text.substr(start, end - start);
        if (!line.empty() && line.back() == '\r') line.pop_back();
        start = end + 1;
        if (line.empty() || line[0] == '#') continue;
        std::vector<std::string> parts;
        size_t p = 0;
        while (p <= line.size()) {
            size_t t = line.find('\t', p);
            if (t == std::string::npos) t = line.size();
            parts.push_back(line.substr(p, t - p));
            if (t == line.size()) break;
            p = t + 1;
        }
        if (parts.size() >= 3 && parts[0] == "class") {
            g_classSize[parts[1]] = atoi(parts[2].c_str());
            ++classes;
        } else if (parts.size() >= 4 && parts[0] == "field") {
            g_fields[parts[1]][parts[2]] = atoi(parts[3].c_str());
            ++fields;
        } else if (parts.size() >= 4 && parts[0] == "base") {
            g_bases[parts[1]].push_back({parts[2], atoi(parts[3].c_str())});
            ++bases;
        }
    }
    g_layoutFile = WideToUtf8(path);
    Log("layouts: %s (%d classes, %d fields, %d bases)", g_layoutFile.c_str(), classes, fields, bases);
}

void DiscoverMetadata() {
    wchar_t buf[MAX_PATH * 2];
    DWORD n = GetModuleFileNameW(nullptr, buf, (DWORD)(sizeof(buf) / sizeof(buf[0])));
    std::wstring exePath(buf, n);
    size_t slash = exePath.find_last_of(L"\\/");
    g_exeDir = slash == std::wstring::npos ? L"" : exePath.substr(0, slash);
    n = GetModuleFileNameW(g_hSelf, buf, (DWORD)(sizeof(buf) / sizeof(buf[0])));
    std::wstring dllPath(buf, n);
    slash = dllPath.find_last_of(L"\\/");
    g_dllDir = slash == std::wstring::npos ? L"" : dllPath.substr(0, slash);
    g_logPath = WideToUtf8(JoinPath(g_dllDir, L"gta_toolkit.log"));

    std::wstring mainPathEnv = GetEnvW(L"GTA_TOOLKIT_SYMBOLS");
    std::wstring mainPath = mainPathEnv.empty() ? JoinPath(g_exeDir, L"gta_sa.symbols.txt") : mainPathEnv;
    LoadSymbolsFile(mainPath, true);

    std::vector<std::wstring> extras;
    std::wstring extraEnv = GetEnvW(L"GTA_TOOLKIT_EXTRA_SYMBOLS");
    if (!extraEnv.empty()) extras.push_back(extraEnv);
    extras.push_back(JoinPath(g_exeDir, L"gta_toolkit_symbols.txt"));
    extras.push_back(JoinPath(g_exeDir, L"gta_sa.symbols.extra.txt"));
    if (!g_symbolSha.empty()) {
        extras.push_back(JoinPath(g_exeDir, L"coop\\symbols\\" + Utf8ToWide(g_symbolSha) + L".txt"));
    }
    extras.push_back(JoinPath(g_dllDir, L"gta_toolkit_symbols.txt"));
    for (const auto& p : extras) LoadSymbolsFile(p, false);

    std::vector<std::wstring> layouts;
    std::wstring layoutEnv = GetEnvW(L"GTA_TOOLKIT_LAYOUT");
    if (!layoutEnv.empty()) layouts.push_back(layoutEnv);
    layouts.push_back(JoinPath(g_exeDir, L"gta_sa.layouts.txt"));
    layouts.push_back(JoinPath(g_exeDir, L"gta_toolkit_layouts.txt"));
    if (!g_symbolSha.empty()) {
        layouts.push_back(JoinPath(g_exeDir, L"coop\\layouts\\" + Utf8ToWide(g_symbolSha) + L".txt"));
    }
    layouts.push_back(JoinPath(g_dllDir, L"gta_sa.layouts.txt"));
    for (const auto& p : layouts) {
        if (FileExists(p)) {
            LoadLayoutsFile(p);
            break;
        }
    }
    Log("init: exeDir=%s dllDir=%s symbols=%zu classes=%zu headerBase=0x%llX", WideToUtf8(g_exeDir).c_str(),
        WideToUtf8(g_dllDir).c_str(), g_symbols.size(), g_classSize.size(), (unsigned long long)g_headerBase);
}

uintptr_t Sym(const char* name) {
    auto it = g_symbols.find(name);
    if (it == g_symbols.end()) return 0;
    return it->second;
}

uintptr_t SymRelocated(const char* name) {
    uintptr_t a = Sym(name);
    if (!a) return 0;
    uintptr_t base = (uintptr_t)GetModuleHandleW(nullptr);
    if (a >= g_headerBase) return base + (a - g_headerBase);
    return a;
}

int ClassSize(const char* cls, int fallback) {
    auto it = g_classSize.find(cls);
    return it == g_classSize.end() ? fallback : it->second;
}

int FieldOffsetRec(const std::string& cls, const std::string& field, int depth) {
    if (depth > 16) return -1;
    auto it = g_fields.find(cls);
    if (it != g_fields.end()) {
        auto jt = it->second.find(field);
        if (jt != it->second.end()) return jt->second;
    }
    auto bt = g_bases.find(cls);
    if (bt != g_bases.end()) {
        for (const auto& b : bt->second) {
            int off = FieldOffsetRec(b.first, field, depth + 1);
            if (off >= 0) return off + b.second;
        }
    }
    return -1;
}

int FieldOffset(const char* cls, const char* field, int fallback) {
    int o = FieldOffsetRec(cls, field, 0);
    return o < 0 ? fallback : o;
}

template <typename T>
T ReadAt(uintptr_t addr) {
    T v{};
    if (addr) memcpy(&v, (const void*)addr, sizeof(T));
    return v;
}

template <typename T>
bool WriteAt(uintptr_t addr, const T& v) {
    if (!addr) return false;
    DWORD old = 0;
    if (!VirtualProtect((void*)addr, sizeof(T), PAGE_EXECUTE_READWRITE, &old)) return false;
    memcpy((void*)addr, &v, sizeof(T));
    VirtualProtect((void*)addr, sizeof(T), old, &old);
    return true;
}
void EnsureForegroundFlag() {
    if (!g_keepForeground) return;
    uintptr_t sym = SymRelocated("ForegroundApp");
    if (!sym) sym = SymRelocated("?ForegroundApp@@3HA");
    if (sym) WriteAt<int32_t>(sym, 1);
}


bool ReadFileRangeInto(const std::wstring& path, uint64_t offset, size_t maxBytes, uint8_t* dest) {
    if (!dest || maxBytes == 0) return false;
    HANDLE h = CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) return false;
    LARGE_INTEGER li{};
    li.QuadPart = (LONGLONG)offset;
    if (!SetFilePointerEx(h, li, nullptr, FILE_BEGIN)) { CloseHandle(h); return false; }
    DWORD got = 0;
    size_t total = 0;
    while (total < maxBytes) {
        DWORD want = (DWORD)std::min<size_t>(maxBytes - total, 1u << 20);
        if (!ReadFile(h, dest + total, want, &got, nullptr) || got == 0) break;
        total += got;
    }
    CloseHandle(h);
    return total > 0;
}

std::wstring GameDataPath(const wchar_t* rel) {
    std::wstring p = g_exeDir;
    if (!p.empty() && p.back() != L'\\' && p.back() != L'/') p += L'\\';
    p += rel;
    return p;
}

// --------------------------------------------------------------------------------------
// Script VM command runner
// --------------------------------------------------------------------------------------
struct ScriptBuf {
    std::vector<uint8_t> code;
    uint16_t nextLocal = 0;

    ScriptBuf& Op(uint16_t op) { code.push_back((uint8_t)(op & 0xFF)); code.push_back((uint8_t)(op >> 8)); return *this; }
    ScriptBuf& Bytes(const void* p, size_t n) { const uint8_t* b = (const uint8_t*)p; code.insert(code.end(), b, b + n); return *this; }
    ScriptBuf& I(int32_t v) { uint8_t t = 1; code.push_back(t); Bytes(&v, 4); return *this; }
    ScriptBuf& F(float v) { uint8_t t = 6; code.push_back(t); Bytes(&v, 4); return *this; }
    ScriptBuf& S(const char* s) {
        uint8_t t = 0x0E;
        size_t n = strlen(s);
        if (n > 23) n = 23;
        uint8_t len = (uint8_t)n;
        code.push_back(t); code.push_back(len); Bytes(s, n); return *this;
    }
    ScriptBuf& S8(const char* s) {
        char buf[8] = {};
        strncpy(buf, s, 7);
        uint8_t t = 0x09;
        code.push_back(t); Bytes(buf, 8); return *this;
    }
    uint16_t OutLocal() { return nextLocal++; }
    ScriptBuf& Out(uint16_t local) { uint8_t t = 3; code.push_back(t); code.push_back((uint8_t)(local & 0xFF)); code.push_back((uint8_t)(local >> 8)); return *this; }
    ScriptBuf& End() { uint8_t t = 0; code.push_back(t); return *this; }
};

struct ScriptResult {
    bool ok = false;
    bool cond = false;
    int32_t locals[32] = {};
    std::string error;
};

int g_scriptSize = 272;
int g_offScriptName = 16;
int g_offBaseIP = 24;
int g_offPCPointer = 32;
int g_offLocals = 108;
int g_offCmpFlag = 245;
int g_offIsMission = 246;

ScriptResult RunScriptBytes(const std::vector<uint8_t>& input, bool mission) {
    ScriptResult res;
    using InitFn = void(__fastcall*)(void*);
    using ProcessFn = uint8_t(__fastcall*)(void*);
    static InitFn initFn = nullptr;
    static ProcessFn processFn = nullptr;
    static int32_t* scriptParams = nullptr;
    if (!initFn) {
        initFn = reinterpret_cast<InitFn>(SymRelocated("?Init@CRunningScript@@QEAAXXZ"));
        processFn = reinterpret_cast<ProcessFn>(SymRelocated("?Process@CRunningScript@@QEAAEXZ"));
        scriptParams = reinterpret_cast<int32_t*>(SymRelocated("?ScriptParams@@3PAHA"));
        if (!scriptParams) scriptParams = reinterpret_cast<int32_t*>(SymRelocated("ScriptParams"));
        g_scriptSize = ClassSize("CRunningScript", 272);
        if (g_scriptSize < 272) g_scriptSize = 272;
        auto opt = [](const char* name, int fallback) { int o = FieldOffsetRec("CRunningScript", name, 0); return o < 0 ? fallback : o; };
        g_offScriptName = opt("ScriptName", 16);
        g_offBaseIP = opt("BaseAddressOfThisScript", 24);
        g_offPCPointer = opt("PCPointer", 32);
        g_offLocals = opt("Locals", 108);
        g_offCmpFlag = opt("CmpFlag", 245);
        g_offIsMission = opt("IsThisAMissionScript", 246);
    }
    if (!initFn || !processFn) {
        res.error = "script VM symbols not resolved";
        return res;
    }
    if (input.size() > 8192) {
        res.error = "script code too large";
        return res;
    }
    std::vector<uint8_t> code = input;
    // Terminate the command chain with WAIT 0 so CRunningScript::Process returns after our command.
    static const uint8_t kWait0[7] = {0x01, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00};
    code.insert(code.end(), kWait0, kWait0 + sizeof(kWait0));

    std::vector<uint8_t> script((size_t)g_scriptSize + 16, 0);
    uint8_t* sp = (uint8_t*)(((uintptr_t)script.data() + 15) & ~(uintptr_t)15);
    memset(sp, 0, (size_t)g_scriptSize);
    initFn(sp);
    strncpy((char*)(sp + g_offScriptName), "toolkit", 7);
    *(uint8_t*)(sp + g_offIsMission) = mission ? 1 : 0;
    uint8_t* base = code.data();
    memcpy(sp + g_offBaseIP, &base, sizeof(base));
    memcpy(sp + g_offPCPointer, &base, sizeof(base));

    int32_t savedParams[32] = {};
    if (scriptParams) memcpy(savedParams, scriptParams, sizeof(savedParams));
    processFn(sp);
    if (scriptParams) memcpy(scriptParams, savedParams, sizeof(savedParams));

    res.cond = *(uint8_t*)(sp + g_offCmpFlag) != 0;
    for (int i = 0; i < 32; ++i) res.locals[i] = *(int32_t*)(sp + g_offLocals + i * 4);
    res.ok = true;
    return res;
}

// --------------------------------------------------------------------------------------
// Entry exits and glowing interior markers
// --------------------------------------------------------------------------------------
std::vector<EntryExitInfo> ReadEntryExits() {
    std::vector<EntryExitInfo> out;
    uintptr_t sym = SymRelocated("CEntryExitManager::mp_poolEntryExits");
    if (!sym) sym = SymRelocated("?mp_poolEntryExits@CEntryExitManager@@2PEAV?$CPool@VCEntryExit@@V1@@@EA");
    if (!sym) return out;
    uintptr_t pool = ReadAt<uintptr_t>(sym);
    if (!pool) return out;
    uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
    int8_t* used = (int8_t*)ReadAt<uintptr_t>(pool + 8);
    int32_t size = ReadAt<int32_t>(pool + 16);
    if (!objects || !used || size <= 0 || size > 4096) return out;
    int stride = ClassSize("CEntryExit", 64);
    int offTitle = FieldOffset("CEntryExit", "cTitle", 0);
    int offRect = FieldOffset("CEntryExit", "rect", 8);
    int offPz = FieldOffset("CEntryExit", "pz", 24);
    int offProt = FieldOffset("CEntryExit", "prot", 28);
    int offSx = FieldOffset("CEntryExit", "spawnx", 32);
    int offSy = FieldOffset("CEntryExit", "spawny", 36);
    int offSz = FieldOffset("CEntryExit", "spawnz", 40);
    int offSrot = FieldOffset("CEntryExit", "spawnrot", 44);
    int offFlags = FieldOffset("CEntryExit", "flags", 48);
    int offArea = FieldOffset("CEntryExit", "areacode", 50);
    int offOpen = FieldOffset("CEntryExit", "openTime", 52);
    int offShut = FieldOffset("CEntryExit", "shutTime", 53);
    int offLink = FieldOffset("CEntryExit", "pLink", 56);
    for (int i = 0; i < size; ++i) {
        if (used[i] < 0) continue;
        uintptr_t e = objects + (uintptr_t)i * (uintptr_t)stride;
        EntryExitInfo info;
        info.index = i;
        char title[32] = {};
        for (int k = 0; k < 8; ++k) title[k] = ReadAt<char>(e + offTitle + (uintptr_t)k);
        info.title = title;
        info.rectL = ReadAt<float>(e + offRect + 0);
        info.rectT = ReadAt<float>(e + offRect + 4);
        info.rectR = ReadAt<float>(e + offRect + 8);
        info.rectB = ReadAt<float>(e + offRect + 12);
        info.x = (info.rectL + info.rectR) * 0.5f;
        info.y = (info.rectT + info.rectB) * 0.5f;
        info.z = ReadAt<float>(e + offPz);
        info.prot = ReadAt<float>(e + offProt);
        info.spawnX = ReadAt<float>(e + offSx);
        info.spawnY = ReadAt<float>(e + offSy);
        info.spawnZ = ReadAt<float>(e + offSz);
        info.spawnRot = ReadAt<float>(e + offSrot);
        info.flags = ReadAt<uint16_t>(e + offFlags);
        info.area = ReadAt<uint8_t>(e + offArea);
        info.openTime = ReadAt<uint8_t>(e + offOpen);
        info.shutTime = ReadAt<uint8_t>(e + offShut);
        info.linked = ReadAt<uintptr_t>(e + offLink) != 0;
        out.push_back(info);
    }
    return out;
}

bool PlaceCone(const MarkerSpec& m) {
    static auto fn = reinterpret_cast<void(__fastcall*)(uint64_t, Vec3&, float, uint8_t, uint8_t, uint8_t, uint8_t, uint16_t, float, int16_t, bool)>(
        SymRelocated("?PlaceMarkerCone@C3dMarkers@@SAX_KAEAVCVector@@MEEEEGMFE@Z"));
    if (!fn) return false;
    Vec3 pos = m.pos;
    fn(m.id, pos, m.size, m.r, m.g, m.b, m.a, m.period, m.pulse, m.rot, m.collision);
    return true;
}

void PlaceMarkersNow() {
    for (const auto& m : g_markers) PlaceCone(m);
}

std::string EntryExitsJson(int limit) {
    auto all = ReadEntryExits();
    if (limit > 0 && (int)all.size() > limit) all.resize((size_t)limit);
    std::ostringstream o;
    o << "{\"ok\":true,\"count\":" << all.size() << ",\"entries\":[";
    for (size_t i = 0; i < all.size(); ++i) {
        if (i) o << ",";
        const auto& e = all[i];
        o << "{\"index\":" << e.index << ",\"title\":" << JsonStr(e.title)
          << ",\"x\":" << JsonNum(e.x) << ",\"y\":" << JsonNum(e.y) << ",\"z\":" << JsonNum(e.z)
          << ",\"rect\":[" << JsonNum(e.rectL) << "," << JsonNum(e.rectT) << "," << JsonNum(e.rectR) << "," << JsonNum(e.rectB) << "]"
          << ",\"prot\":" << JsonNum(e.prot) << ",\"spawn\":[" << JsonNum(e.spawnX) << "," << JsonNum(e.spawnY) << "," << JsonNum(e.spawnZ) << "]"
          << ",\"spawnrot\":" << JsonNum(e.spawnRot) << ",\"flags\":" << (int)e.flags << ",\"area\":" << (int)e.area
          << ",\"open\":" << (int)e.openTime << ",\"shut\":" << (int)e.shutTime << ",\"linked\":" << (e.linked ? "true" : "false")
          << "}";
    }
    o << "]}";
    return o.str();
}

// --------------------------------------------------------------------------------------
// Game helpers
// --------------------------------------------------------------------------------------
void* FindPlayerPedFn() {
    static auto fn = reinterpret_cast<void* (__cdecl*)(int)>(SymRelocated("?FindPlayerPed@@YAPEAVCPlayerPed@@H@Z"));
    return fn ? fn(0) : nullptr;
}

int GetPedRefFn(void* ped) {
    static auto fn = reinterpret_cast<int(__fastcall*)(void*)>(SymRelocated("?GetPedRef@CPools@@SAHPEAVCPed@@@Z"));
    return (fn && ped) ? fn(ped) : -1;
}

void* GetWeaponInfoFn(int type, uint8_t skill) {
    static auto fn = reinterpret_cast<void* (__fastcall*)(int, uint8_t)>(SymRelocated("?GetWeaponInfo@CWeaponInfo@@SAPEAV1@W4eWeaponType@@C@Z"));
    return fn ? fn(type, skill) : nullptr;
}

uintptr_t VehicleFromHandle(int handle) {
    if (handle < 0) return 0;
    uintptr_t poolSym = SymRelocated("?ms_pVehiclePool@CPools@@2PEAV?$CPool@VCVehicle@@$$BY0MEA@D@@EA");
    if (!poolSym) poolSym = SymRelocated("CPools::ms_pVehiclePool");
    uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
    if (!pool) return 0;
    uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
    uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
    int32_t size = ReadAt<int32_t>(pool + 16);
    int slot = handle >> 8;
    int ref = handle & 0xFF;
    if (!objects || !flags || slot < 0 || slot >= size || ReadAt<uint8_t>(flags + (uintptr_t)slot) != (uint8_t)ref)
        return 0;
    return objects + (uintptr_t)slot * 3136;
}

int ModelStatus(int model) {
    if (model < 0) return -1;
    uintptr_t base = SymRelocated("?ms_aInfoForModel@CStreaming@@2PAVCStreamingInfo@@A");
    if (!base) return -1;
    int stride = ClassSize("CStreamingInfo", 20);
    int off = FieldOffset("CStreamingInfo", "m_status", 16);
    return (int)ReadAt<uint8_t>(base + (uintptr_t)model * (uintptr_t)stride + (uintptr_t)off);
}

bool LoadModelNow(int model);
bool LoadVehicleUpgradeNow(int model) {
    static auto req = reinterpret_cast<void(__fastcall*)(int, int)>(SymRelocated("?RequestVehicleUpgrade@CStreaming@@SAXHH@Z"));
    static auto has = reinterpret_cast<bool(__fastcall*)(int)>(SymRelocated("?HasVehicleUpgradeLoaded@CStreaming@@SA_NH@Z"));
    static auto load = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?LoadAllRequestedModels@CStreaming@@SAX_N@Z"));
    if (!req || !has || !load) return LoadModelNow(model);
    for (int attempt = 0; attempt < 4; ++attempt) {
        if (has(model)) return true;
        req(model, 0);
        load(false);
        if (has(model)) return true;
    }
    return false;
}

bool LoadModelNow(int model) {
    if (model < 0) return false;
    static auto req = reinterpret_cast<void(__fastcall*)(int, int)>(SymRelocated("?RequestModel@CStreaming@@SAXHH@Z"));
    static auto load = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?LoadAllRequestedModels@CStreaming@@SAX_N@Z"));
    if (!req || !load) return false;
    // Model 7 (MALE01) gates animation-file loads; keep it loaded and pinned.
    if (model != 7) {
        if (ModelStatus(7) != 1) {
            req(7, 2);
            load(false);
        } else {
            req(7, 2);
        }
    }
    if (ModelStatus(model) == 1) return true;
    for (int attempt = 0; attempt < 4; ++attempt) {
        req(model, 0);
        load(false);
        if (ModelStatus(model) == 1) return true;
    }
    return false;
}

void GetEntityPos(void* entity, float& x, float& y, float& z, float* heading) {
    x = y = z = 0.0f;
    if (heading) *heading = 0.0f;
    if (!entity) return;
    int matOff = FieldOffset("CEntity", "m_pMat", 24);
    uintptr_t mat = ReadAt<uintptr_t>((uintptr_t)entity + (uintptr_t)matOff);
    if (mat) {
        int tx = FieldOffset("CMatrix", "tx", 48), ty = FieldOffset("CMatrix", "ty", 52), tz = FieldOffset("CMatrix", "tz", 56);
        x = ReadAt<float>(mat + (uintptr_t)tx);
        y = ReadAt<float>(mat + (uintptr_t)ty);
        z = ReadAt<float>(mat + (uintptr_t)tz);
        if (heading) {
            int offHead = FieldOffset("CPed", "m_fCurrentHeading", 1724);
            *heading = ReadAt<float>((uintptr_t)entity + (uintptr_t)offHead);
        }
    } else {
        int trOff = FieldOffset("CEntity", "m_transform", 8);
        uintptr_t tr = (uintptr_t)entity + (uintptr_t)trOff;
        x = ReadAt<float>(tr + 0);
        y = ReadAt<float>(tr + 4);
        z = ReadAt<float>(tr + 8);
        if (heading) *heading = ReadAt<float>(tr + 12);
    }
}

int FieldInt(void* base, const char* cls, const char* field, int fallbackOffset) {
    if (!base) return 0;
    int off = FieldOffset(cls, field, fallbackOffset);
    return ReadAt<int32_t>((uintptr_t)base + (uintptr_t)off);
}

float FieldFloat(void* base, const char* cls, const char* field, int fallbackOffset) {
    if (!base) return 0.0f;
    int off = FieldOffset(cls, field, fallbackOffset);
    return ReadAt<float>((uintptr_t)base + (uintptr_t)off);
}

std::string ErrJson(const std::string& e);

struct NearbyEntity {
    int slot = 0;
    int ref = 0;
    int model = 0;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float health = 0.0f;
    float dist = 0.0f;
    bool local = false;
    uintptr_t ptr = 0;
};

template <class F>
std::string NearbyPoolJson(const char* poolSym1, const char* poolSym2, const char* strideClass, int strideFallback,
                           const char* healthClass, const char* healthField, int healthFallback,
                           float cx, float cy, float cz, float radius, int limit, int filterModel, F&& isLocal) {
    uintptr_t poolSym = SymRelocated(poolSym1);
    if (!poolSym) poolSym = SymRelocated(poolSym2);
    uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
    if (!pool) return ErrJson("pool symbol not found");
    uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
    uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
    int size = ReadAt<int32_t>(pool + 16);
    if (!objects || !flags || size <= 0 || size > 8192) return ErrJson("invalid pool");
    int stride = ClassSize(strideClass, strideFallback);
    std::vector<NearbyEntity> found;
    for (int slot = 0; slot < size; ++slot) {
        uint8_t fl = ReadAt<uint8_t>(flags + (uintptr_t)slot);
        if (fl & 0x80) continue;  // CPool byte map: bit 7 set means free slot
        uintptr_t e = objects + (uintptr_t)slot * (uintptr_t)stride;
        int model = ReadAt<int32_t>(e + (uintptr_t)FieldOffset("CEntity", "m_nModelIndex", 46)) & 0xFFFF;
        if (model < 0 || model > 30000) continue;
        if (filterModel >= 0 && model != filterModel) continue;
        float x = 0, y = 0, z = 0;
        GetEntityPos((void*)e, x, y, z, nullptr);
        if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z)) continue;
        float dx = x - cx, dy = y - cy, dz = z - cz;
        float d = std::sqrt(dx * dx + dy * dy + dz * dz);
        if (d > radius) continue;
        NearbyEntity ne;
        ne.slot = slot; ne.ref = (int)fl; ne.model = model;
        ne.x = x; ne.y = y; ne.z = z;
        ne.health = FieldFloat((void*)e, healthClass, healthField, healthFallback);
        ne.dist = d; ne.local = isLocal(e); ne.ptr = e;
        found.push_back(ne);
    }
    std::sort(found.begin(), found.end(), [](const NearbyEntity& a, const NearbyEntity& b) { return a.dist < b.dist; });
    int total = (int)found.size();
    if (limit > 0 && (int)found.size() > limit) found.resize((size_t)limit);
    std::ostringstream o;
    o << "{\"ok\":true,\"total\":" << total << ",\"entities\":[";
    for (size_t i = 0; i < found.size(); ++i) {
        if (i) o << ",";
        const auto& e = found[i];
        o << "{\"slot\":" << e.slot << ",\"ref\":" << e.ref << ",\"model\":" << e.model
          << ",\"x\":" << JsonNum(e.x) << ",\"y\":" << JsonNum(e.y) << ",\"z\":" << JsonNum(e.z)
          << ",\"health\":" << JsonNum(e.health) << ",\"distance\":" << JsonNum(e.dist)
          << ",\"local\":" << (e.local ? "true" : "false")
          << ",\"ptr\":\"" << [&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)e.ptr); return std::string(b); }() << "\"}";
    }
    o << "]}";
    return o.str();
}

std::string BrainListJson() {
    uintptr_t sfb = SymRelocated("CTheScripts::ScriptsForBrains");
    if (!sfb) sfb = SymRelocated("?ScriptsForBrains@CTheScripts@@2VCScriptsForBrains@@A");
    if (!sfb) return ErrJson("ScriptsForBrains symbol not found");
    int stride = ClassSize("script_brain_struct", 20);
    int offIdx = FieldOffset("script_brain_struct", "StreamedScriptIndex", 0);
    int offType = FieldOffset("script_brain_struct", "TypeOfBrain", 2);
    int offGroup = FieldOffset("script_brain_struct", "ObjectGroupingID", 3);
    int offActive = FieldOffset("script_brain_struct", "bBrainActive", 4);
    int offRange = FieldOffset("script_brain_struct", "ObjectBrainActivationRange", 8);
    int offName = FieldOffset("script_brain_struct", "ScriptName", 12);
    int offPed = FieldOffset("script_brain_struct", "RandomPedData", 12);
    uintptr_t sb = SymRelocated("CTheScripts::StreamedScripts");
    if (!sb) sb = SymRelocated("?StreamedScripts@CTheScripts@@2VCStreamedScripts@@A");
    int ssStride = ClassSize("streamed_script_struct", 40);
    int offSsName = FieldOffset("streamed_script_struct", "Filename", 12);
    std::ostringstream o;
    o << "{\"ok\":true,\"brains\":[";
    bool first = true;
    for (int i = 0; i < 70; ++i) {
        uintptr_t e = sfb + (uintptr_t)i * (uintptr_t)stride;
        int idx = (int)ReadAt<int16_t>(e + (uintptr_t)offIdx);
        int type = (int)(int8_t)ReadAt<int8_t>(e + (uintptr_t)offType);
        if (idx < 0 && type < 0) continue;
        if (!first) o << ",";
        first = false;
        int group = (int)(int8_t)ReadAt<int8_t>(e + (uintptr_t)offGroup);
        bool active = ReadAt<uint8_t>(e + (uintptr_t)offActive) != 0;
        float range = ReadAt<float>(e + (uintptr_t)offRange);
        char bname[16] = {};
        if (type >= 3 && type <= 5) {
            for (int k = 0; k < 8; ++k) bname[k] = ReadAt<char>(e + (uintptr_t)offName + (uintptr_t)k);
        }
        char sname[32] = {};
        if (sb && idx >= 0 && idx < 80) {
            uintptr_t se = sb + (uintptr_t)idx * (uintptr_t)ssStride;
            for (int k = 0; k < 20; ++k) sname[k] = ReadAt<char>(se + (uintptr_t)offSsName + (uintptr_t)k);
        }
        int pedModel = 0, chance = 0;
        if (type == 0 || type == 1 || type == 2) {
            pedModel = (int)ReadAt<int16_t>(e + (uintptr_t)offPed);
            chance = (int)ReadAt<uint16_t>(e + (uintptr_t)offPed + 2);
        }
        o << "{\"index\":" << i << ",\"streamed_index\":" << idx
          << ",\"script\":\"" << JsonEscape(sname) << "\",\"type\":" << type
          << ",\"group\":" << group << ",\"active\":" << (active ? "true" : "false")
          << ",\"range\":" << JsonNum(range) << ",\"brain_name\":\"" << JsonEscape(bname)
          << "\",\"ped_model\":" << pedModel << ",\"chance\":" << chance << "}";
    }
    o << "]}";
    return o.str();
}

std::string StateJson() {
    void* p = FindPlayerPedFn();
    if (!p) return "{\"ok\":true,\"player\":null}";
    float x, y, z, heading = 0.0f;
    GetEntityPos(p, x, y, z, &heading);
    int handle = GetPedRefFn(p);
    float health = FieldFloat(p, "CPed", "m_nHealth", 1700);
    float armour = FieldFloat(p, "CPed", "m_nArmour", 1708);
    int money = 0;
    {
        uintptr_t players = SymRelocated("?Players@CWorld@@2PAVCPlayerInfo@@A");
        uintptr_t focusAddr = SymRelocated("?PlayerInFocus@CWorld@@2EA");
        int focus = focusAddr ? (int)(*reinterpret_cast<uint8_t*>(focusAddr)) : 0;
        if (focus < 0 || focus > 3) focus = 0;
        int stride = ClassSize("CPlayerInfo", 464);
        int scoreOff = FieldOffset("CPlayerInfo", "Score", 240);
        if (players && stride > 0) money = ReadAt<int32_t>(players + (uintptr_t)focus * (uintptr_t)stride + (uintptr_t)scoreOff);
        else money = FieldInt(p, "CPed", "m_MoneyCarried", 2338) & 0xFFFF;
    }
    int model = FieldInt(p, "CEntity", "m_nModelIndex", 46) & 0xFFFF;
    int area = (int8_t)FieldInt(p, "CEntity", "m_areaCode", 67);
    int pedState = FieldInt(p, "CPed", "m_nPedState", 1684);
    std::ostringstream o;
    o << "{\"ok\":true,\"player\":{\"ptr\":" << JsonStr([&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)(uintptr_t)p); return std::string(b); }())
      << ",\"handle\":" << handle << ",\"model\":" << model << ",\"x\":" << JsonNum(x) << ",\"y\":" << JsonNum(y)
      << ",\"z\":" << JsonNum(z) << ",\"heading\":" << JsonNum(heading) << ",\"health\":" << health
      << ",\"armour\":" << armour << ",\"money\":" << money << ",\"area\":" << area << ",\"ped_state\":" << pedState;
    {
        int curSlot = (int)(int8_t)ReadAt<int8_t>((uintptr_t)p + (uintptr_t)FieldOffset("CPed", "m_nCurrentWeapon", 2260));
        int slotsOff = FieldOffset("CPed", "m_WeaponSlots", 1832);
        int wStride = ClassSize("CWeapon", 32);
        int wType = -1, wClip = 0, wTotal = 0;
        if (curSlot >= 0 && curSlot < 13) {
            uintptr_t w = (uintptr_t)p + (uintptr_t)slotsOff + (uintptr_t)curSlot * (uintptr_t)wStride;
            wType = (int)ReadAt<int32_t>(w + (uintptr_t)FieldOffset("CWeapon", "m_eWeaponType", 0));
            wClip = ReadAt<int32_t>(w + (uintptr_t)FieldOffset("CWeapon", "m_nAmmoInClip", 8));
            wTotal = ReadAt<int32_t>(w + (uintptr_t)FieldOffset("CWeapon", "m_nAmmoTotal", 12));
        }
        o << ",\"weapon\":{\"slot\":" << curSlot << ",\"type\":" << wType << ",\"clip\":" << wClip << ",\"total\":" << wTotal << "}";
    }
    void* v = nullptr;
    static auto fv = reinterpret_cast<void* (__fastcall*)(int, bool)>(SymRelocated("?FindPlayerVehicle@@YAPEAVCVehicle@@H_N@Z"));
    if (fv) v = fv(0, false);
    if (v) {
        float vx, vy, vz;
        GetEntityPos(v, vx, vy, vz, nullptr);
        int vmodel = FieldInt(v, "CEntity", "m_nModelIndex", 46) & 0xFFFF;
        float vhealth = FieldFloat(v, "CVehicle", "m_nHealth", 1572);
        o << ",\"vehicle\":{\"ptr\":" << JsonStr([&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)(uintptr_t)v); return std::string(b); }())
          << ",\"model\":" << vmodel << ",\"x\":" << JsonNum(vx) << ",\"y\":" << JsonNum(vy) << ",\"z\":" << JsonNum(vz)
          << ",\"health\":" << vhealth << "}";
    }
    o << "}}";
    return o.str();
}

std::string ErrJson(const std::string& e) { return "{\"ok\":false,\"error\":" + JsonStr(e) + "}"; }

// --------------------------------------------------------------------------------------
// Original frontend menus (CMenuManager) and script menus (CMenuSystem)
// --------------------------------------------------------------------------------------
std::string CStringAt(uintptr_t addr, int maxLen) {
    std::string s;
    for (int i = 0; i < maxLen; ++i) {
        char c = ReadAt<char>(addr + (uintptr_t)i);
        if (!c) break;
        s.push_back(c);
    }
    return s;
}

const char* TextGet(const char* key) {
    static auto get = reinterpret_cast<const char* (__fastcall*)(void*, const char*)>(
        SymRelocated("?Get@CText@@QEAAPEADPEBD@Z"));
    static uintptr_t text = SymRelocated("?TheText@@3VCText@@A");
    if (!get || !text || !key || !*key) return nullptr;
    return get((void*)text, key);
}

uintptr_t ScreensTable() {
    uintptr_t sym = SymRelocated("aScreens");
    uintptr_t p = sym ? ReadAt<uintptr_t>(sym) : 0;
    uintptr_t base = (uintptr_t)GetModuleHandleW(nullptr);
    if (p && p < base) p = base + (p - g_headerBase);
    if (!p) p = SymRelocated("aScreensPC");
    return p;
}

std::string MenuEntriesJson(uintptr_t base, bool withText) {
    int offAction = FieldOffset("sMenuEntry", "m_nAction", 0);
    int offName = FieldOffset("sMenuEntry", "m_szName", 1);
    int offTextType = FieldOffset("sMenuEntry", "m_nTextType", 9);
    int offTarget = FieldOffset("sMenuEntry", "m_nTargetMenu", 10);
    int offX = FieldOffset("sMenuEntry", "m_nX", 12);
    int offY = FieldOffset("sMenuEntry", "m_nY", 14);
    int offAlign = FieldOffset("sMenuEntry", "m_nAlign", 16);
    int stride = ClassSize("sMenuEntry", 18);
    std::ostringstream o;
    o << "[";
    bool first = true;
    for (int i = 0; i < 12; ++i) {
        uintptr_t e = base + (uintptr_t)offName + (uintptr_t)i * (uintptr_t)stride;
        int action = (int)(uint8_t)ReadAt<uint8_t>(e + (uintptr_t)(offAction - offName));
        int textType = (int)(int8_t)ReadAt<int8_t>(e + (uintptr_t)(offTextType - offName));
        int target = (int)(int8_t)ReadAt<int8_t>(e + (uintptr_t)(offTarget - offName));
        int x = (int)ReadAt<int16_t>(e + (uintptr_t)(offX - offName));
        int y = (int)ReadAt<int16_t>(e + (uintptr_t)(offY - offName));
        int align = (int)(int8_t)ReadAt<int8_t>(e + (uintptr_t)(offAlign - offName));
        char keyChars[16] = {};
        for (int k = 0; k < 8; ++k) keyChars[k] = ReadAt<char>(e + (uintptr_t)k);
        std::string key(keyChars);
        if (action == 0 && key.empty()) continue;
        if (!first) o << ",";
        first = false;
        const char* text = (withText && !key.empty()) ? TextGet(key.c_str()) : nullptr;
        o << "{\"index\":" << i << ",\"action\":" << action << ",\"key\":" << JsonStr(key)
          << ",\"text\":" << (text ? JsonStr(text) : "null")
          << ",\"textType\":" << textType << ",\"target\":" << target
          << ",\"x\":" << x << ",\"y\":" << y << ",\"align\":" << align << "}";
    }
    o << "]";
    return o.str();
}

std::string MenuScreenJson(uintptr_t table, int screen, bool withText) {
    int stride = ClassSize("sMenuScreen", 226);
    uintptr_t base = table + (uintptr_t)screen * (uintptr_t)stride;
    int offTitle = FieldOffset("sMenuScreen", "m_szTitle", 0);
    int offParent = FieldOffset("sMenuScreen", "m_nParentScreen", 8);
    int offParentOpt = FieldOffset("sMenuScreen", "m_nParentOption", 9);
    int offEntries = FieldOffset("sMenuScreen", "m_aEntries", 10);
    char titleChars[16] = {};
    for (int k = 0; k < 8; ++k) titleChars[k] = ReadAt<char>(base + (uintptr_t)offTitle + (uintptr_t)k);
    std::string title(titleChars);
    int parent = (int)(int8_t)ReadAt<int8_t>(base + (uintptr_t)offParent);
    int parentOpt = (int)(int8_t)ReadAt<int8_t>(base + (uintptr_t)offParentOpt);
    const char* text = (withText && !title.empty()) ? TextGet(title.c_str()) : nullptr;
    std::ostringstream o;
    o << "{\"screen\":" << screen << ",\"titleKey\":" << JsonStr(title)
      << ",\"title\":" << (text ? JsonStr(text) : "null")
      << ",\"parent\":" << parent << ",\"parentOption\":" << parentOpt
      << ",\"entries\":" << MenuEntriesJson(base + (uintptr_t)offEntries, withText) << "}";
    return o.str();
}

std::string MenuStateJson(bool full) {
    uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
    if (!mgr) return ErrJson("FrontEndMenuManager symbol not found");
    auto off = [](const char* f, int fb) { return FieldOffset("CMenuManager", f, fb); };
    bool active = ReadAt<uint8_t>(mgr + (uintptr_t)off("m_bMenuActive", 88)) != 0;
    bool mainMenu = ReadAt<uint8_t>(mgr + (uintptr_t)off("m_MainMenu", 241)) != 0;
    bool inOptions = ReadAt<uint8_t>(mgr + (uintptr_t)off("InOptionsMenu", 116)) != 0;
    bool map = ReadAt<uint8_t>(mgr + (uintptr_t)off("DisplayingMap", 85)) != 0;
    bool textures = ReadAt<uint8_t>(mgr + (uintptr_t)off("TexturesLoaded", 472)) != 0;
    bool wantsOpen = ReadAt<uint8_t>(mgr + (uintptr_t)off("m_bWantsToOpenMenu", 47)) != 0;
    bool wantsClose = ReadAt<uint8_t>(mgr + (uintptr_t)off("m_bWantsToCloseMenu", 46)) != 0;
    int screen = (int)(int8_t)ReadAt<int8_t>(mgr + (uintptr_t)off("CurrentScreen", 473));
    int prev = (int)(int8_t)ReadAt<int8_t>(mgr + (uintptr_t)off("PreviousScreen", 474));
    int option = ReadAt<int32_t>(mgr + (uintptr_t)off("CurrentOption", 80));
    int helper = ReadAt<int32_t>(mgr + (uintptr_t)off("CurrentHelperMessage", 7060));
    int lang = ReadAt<uint8_t>(mgr + (uintptr_t)off("m_PrefsLanguage", 128));
    int saveSlot = ReadAt<int32_t>(mgr + (uintptr_t)off("m_nSaveSlotChosen", 7216));
    int maxScreen = 56;
    bool validScreen = screen >= 0 && screen < maxScreen;
    std::ostringstream o;
    o << "{\"ok\":true,\"active\":" << (active ? "true" : "false")
      << ",\"main_menu\":" << (mainMenu ? "true" : "false")
      << ",\"in_options\":" << (inOptions ? "true" : "false")
      << ",\"displaying_map\":" << (map ? "true" : "false")
      << ",\"textures_loaded\":" << (textures ? "true" : "false")
      << ",\"wants_open\":" << (wantsOpen ? "true" : "false")
      << ",\"wants_close\":" << (wantsClose ? "true" : "false")
      << ",\"current_screen\":" << screen << ",\"previous_screen\":" << prev
      << ",\"current_option\":" << option << ",\"helper\":" << helper << ",\"language\":" << lang
      << ",\"save_slot\":" << saveSlot;
    uintptr_t table = ScreensTable();
    if (validScreen && table) {
        o << ",\"screen\":" << MenuScreenJson(table, screen, true);
        // convenience fields for current option
        int stride = ClassSize("sMenuEntry", 18);
        uintptr_t entBase = table + (uintptr_t)screen * (uintptr_t)ClassSize("sMenuScreen", 226)
                            + (uintptr_t)FieldOffset("sMenuScreen", "m_aEntries", 10);
        if (option >= 0 && option < 12) {
            uintptr_t e = entBase + (uintptr_t)option * (uintptr_t)stride;
            char keyChars[16] = {};
            for (int k = 0; k < 8; ++k) keyChars[k] = ReadAt<char>(e + (uintptr_t)FieldOffset("sMenuEntry", "m_szName", 1) + (uintptr_t)k);
            std::string key(keyChars);
            int action = (int)(uint8_t)ReadAt<uint8_t>(e + (uintptr_t)FieldOffset("sMenuEntry", "m_nAction", 0));
            o << ",\"current_entry\":{\"index\":" << option << ",\"action\":" << action << ",\"key\":" << JsonStr(key) << "}";
        }
    }
    o << "}";
    return o.str();
}

std::string MenuScreensJson(bool withText) {
    uintptr_t table = ScreensTable();
    if (!table) return ErrJson("aScreens table not found");
    std::ostringstream o;
    o << "{\"ok\":true,\"count\":56,\"screens\":[";
    for (int i = 0; i < 56; ++i) {
        if (i) o << ",";
        o << MenuScreenJson(table, i, withText);
    }
    o << "]}";
    return o.str();
}

std::string ScriptMenuStateJson() {
    uintptr_t inUseSym = SymRelocated("?MenuInUse@CMenuSystem@@2PAEA");
    uintptr_t numSym = SymRelocated("?MenuNumber@@3PAPEAVCSelectableMenu@@A");
    uintptr_t curSym = SymRelocated("?CurrentMenuInUse@CMenuSystem@@2CA");
    if (!inUseSym || !numSym) return ErrJson("CMenuSystem symbols not found");
    int stride = ClassSize("CSelectableMenu", 1048);
    auto off = [](const char* f, int fb) { return FieldOffset("CSelectableMenu", f, fb); };
    int offType = off("type", 64), offItem = off("Item", 65), offHeader = off("MainHeader", 972);
    int offItemActive = off("ItemActive", 982), offFirstNum = off("FirstNumberToInsert", 548);
    int offTotalItems = off("TotalItemsInThisMenu", 1014), offTotalCols = off("TotalColumnsInThisMenu", 1015);
    int offInput = off("InputEnabled", 1016), offSelected = off("CurrentSelectedItem", 1045);
    int offOption = off("CurrentOptionInUse", 1046);
    int current = (int)(int8_t)ReadAt<int8_t>(curSym);
    std::ostringstream o;
    o << "{\"ok\":true,\"current\":" << current << ",\"menus\":[";
    bool first = true;
    for (int id = 0; id < 2; ++id) {
        bool used = ReadAt<uint8_t>(inUseSym + (uintptr_t)id) != 0;
        uintptr_t m = used ? ReadAt<uintptr_t>(numSym + (uintptr_t)id * sizeof(uintptr_t)) : 0;
        if (!used || !m) continue;
        if (!first) o << ",";
        first = false;
        int type = (int)ReadAt<uint8_t>(m + (uintptr_t)offType);
        int total = (int)ReadAt<uint8_t>(m + (uintptr_t)offTotalItems);
        int cols = (int)ReadAt<uint8_t>(m + (uintptr_t)offTotalCols);
        int sel = (int)(int8_t)ReadAt<int8_t>(m + (uintptr_t)offSelected);
        int opt = (int)(int8_t)ReadAt<int8_t>(m + (uintptr_t)offOption);
        bool input = ReadAt<uint8_t>(m + (uintptr_t)offInput) != 0;
        char header[16] = {};
        for (int k = 0; k < 10; ++k) header[k] = ReadAt<char>(m + (uintptr_t)offHeader + (uintptr_t)k);
        o << "{\"id\":" << id << ",\"ptr\":\"" << [&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)m); return std::string(b); }()
          << "\",\"type\":" << type << ",\"header\":" << JsonStr(std::string(header))
          << ",\"input\":" << (input ? "true" : "false") << ",\"total\":" << total << ",\"columns\":" << cols
          << ",\"selected\":" << sel << ",\"option\":" << opt;
        if (type == 1) {
            // Grid menu: the first 64 bytes are the car-colour indexes of its cells (8x8).
            o << ",\"grid_colors\":[";
            for (int i = 0; i < 64; ++i) {
                if (i) o << ",";
                o << (int)ReadAt<uint8_t>(m + (uintptr_t)i);
            }
            o << "],\"items\":[],\"columns_data\":[]}";
            continue;
        }
        o << ",\"items\":[";
        for (int i = 0; i < 12; ++i) {
            if (i) o << ",";
            char text[16] = {};
            for (int k = 0; k < 10; ++k) text[k] = ReadAt<char>(m + (uintptr_t)offItem + (uintptr_t)i * 10 + (uintptr_t)k);
            bool active = ReadAt<uint8_t>(m + (uintptr_t)offItemActive + (uintptr_t)i) != 0;
            int firstNum = ReadAt<int32_t>(m + (uintptr_t)offFirstNum + (uintptr_t)i * 4);
            o << "{\"index\":" << i << ",\"text\":" << JsonStr(std::string(text))
              << ",\"active\":" << (active ? "true" : "false") << ",\"first\":" << firstNum << "}";
        }
        o << "],\"columns_data\":[";
        for (int col = 0; col < cols && col < 4; ++col) {
            if (col) o << ",";
            char chead[16] = {};
            int offColHead = FieldOffset("CSelectableMenu", "ColumnHeader", 932);
            if (offColHead >= 0)
                for (int k = 0; k < 10; ++k) chead[k] = ReadAt<char>(m + (uintptr_t)offColHead + (uintptr_t)col * 10 + (uintptr_t)k);
            o << "{\"header\":" << JsonStr(std::string(chead)) << ",\"items\":[";
            for (int row = 0; row < 12 && row < total; ++row) {
                if (row) o << ",";
                char text[16] = {};
                for (int k = 0; k < 10; ++k)
                    text[k] = ReadAt<char>(m + (uintptr_t)offItem + (uintptr_t)(col * 12 + row) * 10 + (uintptr_t)k);
                int firstNum = ReadAt<int32_t>(m + (uintptr_t)offFirstNum + (uintptr_t)(col * 12 + row) * 4);
                int secondNum = ReadAt<int32_t>(m + (uintptr_t)FieldOffset("CSelectableMenu", "SecondNumberToInsert", 740) + (uintptr_t)(col * 12 + row) * 4);
                o << "{\"text\":" << JsonStr(std::string(text)) << ",\"first\":" << firstNum << ",\"second\":" << secondNum << "}";
            }
            o << "]}";
        }
        o << "]}";
    }
    o << "]}";
    return o.str();
}



uintptr_t PadPtr();

struct PadFieldDef { const char* name; int fallback; };
constexpr int kPadFieldCount = 24;
const PadFieldDef kPadFields[kPadFieldCount] = {
    {"LeftStickX", 0}, {"LeftStickY", 2}, {"RightStickX", 4}, {"RightStickY", 6},
    {"LeftShoulder1", 8}, {"LeftShoulder2", 10}, {"RightShoulder1", 12}, {"RightShoulder2", 14},
    {"DPadUp", 16}, {"DPadDown", 18}, {"DPadLeft", 20}, {"DPadRight", 22}, {"Start", 24}, {"Select", 26},
    {"ButtonSquare", 28}, {"ButtonTriangle", 30}, {"ButtonCross", 32}, {"ButtonCircle", 34},
    {"ShockButtonL", 36}, {"ShockButtonR", 38}, {"m_bChatIndicated", 40}, {"m_bPedWalk", 42},
    {"m_bVehicleMouseLook", 44}, {"m_bRadioTrackSkip", 46},
};
int16_t g_padOverride[kPadFieldCount] = {};
uint8_t g_padOverrideOn[kPadFieldCount] = {};
int g_padFieldOff[kPadFieldCount] = {};
int16_t g_keyOverride[16] = {};
int g_keyFieldOff[16] = {};
uint8_t g_keyOverrideOn[16] = {};
int g_keyCount = 0;
uintptr_t g_padUpdateAddr = 0;
uint8_t g_padOriginal[14] = {};
bool g_padHookInstalled = false;
int g_mouseLeftOverride = -1;
int g_mouseRightOverride = -1;
bool g_mouseMoveOverride = false;
float g_mouseMoveX = 0.0f;
float g_mouseMoveY = 0.0f;
int g_padMacroMode = 0; // 1 tap Cross, 2 alternate Cross/Circle
int g_padMacroStep = 0;
int g_padMacroInterval = 45;
uint32_t g_padMacroNext = 0;
uint32_t g_padMacroEnd = 0;

int KeyFieldOffset(const std::string& name) {
    int ascii = FieldOffset("CKeyboardState", "kAscii", 24);
    if (name.size() == 1) return ascii + (int)(unsigned char)name[0] * 2;
    if (name == "space") return ascii + 32 * 2;
    struct K { const char* n; const char* f; int fb; };
    static const K table[] = {
        {"tab", "kTAB", 598}, {"enter", "kENTER", 602}, {"numpad_enter", "kNUMPAD_ENTER", 572},
        {"capslock", "kCAPSLK", 600}, {"del", "kDEL", 540}, {"pgup", "kPGUP", 546}, {"pgdn", "kPGDN", 548},
        {"esc", "kESC", 536}, {"up", "kUP", 550}, {"down", "kDOWN", 552},
        {"left", "kLEFT", 554}, {"right", "kRIGHT", 556}, {"backspace", "kBACKSP", 596},
        {"lshift", "kLSHIFT", 604}, {"rshift", "kRSHIFT", 606}, {"lalt", "kLALT", 614},
        {"lctrl", "kLCTRL", 610}, {"f1", "kFunc", 0},
    };
    for (const auto& k : table) {
        if (name == k.n) {
            if (std::string(k.n) == "f1") return 0;
            return FieldOffset("CKeyboardState", k.f, k.fb);
        }
    }
    return -1;
}
void ApplyKeyOverridesToTemp() {
    uintptr_t temp = SymRelocated("?TempKeyState@CPad@@2VCKeyboardState@@A");
    if (!temp) return;
    for (int i = 0; i < g_keyCount; ++i) {
        if (!g_keyOverrideOn[i]) continue;
        int off = g_keyFieldOff[i];
        if (off >= 0) memcpy((void*)(temp + (uintptr_t)off), &g_keyOverride[i], sizeof(int16_t));
    }
}

void __fastcall PadUpdateHook();
void PadWriteJump() {
    if (!g_padUpdateAddr) return;
    uint8_t code[14] = {0xFF, 0x25, 0x00, 0x00, 0x00, 0x00};
    void* dest = (void*)&PadUpdateHook;
    memcpy(code + 6, &dest, sizeof(dest));
    memcpy((void*)g_padUpdateAddr, code, sizeof(code));
    FlushInstructionCache(GetCurrentProcess(), (void*)g_padUpdateAddr, sizeof(code));
}
void ApplyPadOverrides() {
    uintptr_t pad = PadPtr();
    if (!pad) return;
    int newOff = FieldOffset("CPad", "NewState", 0);
    for (int i = 0; i < kPadFieldCount; ++i) {
        if (!g_padFieldOff[i]) g_padFieldOff[i] = FieldOffset("CControllerState", kPadFields[i].name, kPadFields[i].fallback);
        if (g_padOverrideOn[i]) {
            int16_t v = g_padOverride[i];
            memcpy((void*)(pad + (uintptr_t)newOff + (uintptr_t)g_padFieldOff[i]), &v, sizeof(v));
        }
    }
}
void ApplyPadMacro() {
    if (!g_padMacroMode) return;
    uint32_t now = GetTickCount();
    if (now >= g_padMacroEnd) {
        g_padMacroMode = 0;
        uintptr_t pad = PadPtr();
        if (pad) {
            for (int i = 0; i < kPadFieldCount; ++i) {
                if (std::string(kPadFields[i].name) == "ButtonCross" || std::string(kPadFields[i].name) == "ButtonCircle") {
                    int off = g_padFieldOff[i] ? g_padFieldOff[i] : FieldOffset("CControllerState", kPadFields[i].name, kPadFields[i].fallback);
                    int16_t zero = 0;
                    memcpy((void*)(pad + (uintptr_t)FieldOffset("CPad", "NewState", 0) + (uintptr_t)off), &zero, sizeof(zero));
                }
            }
        }
        return;
    }
    uintptr_t pad = PadPtr();
    if (!pad) return;
    int newOff = FieldOffset("CPad", "NewState", 0);
    auto setBtn = [&](const char* name, int16_t val) {
        for (int i = 0; i < kPadFieldCount; ++i) {
            if (std::string(kPadFields[i].name) == name) {
                int off = g_padFieldOff[i] ? g_padFieldOff[i] : FieldOffset("CControllerState", name, kPadFields[i].fallback);
                memcpy((void*)(pad + (uintptr_t)newOff + (uintptr_t)off), &val, sizeof(val));
                return;
            }
        }
    };
    if (now >= g_padMacroNext) {
        g_padMacroNext = now + (uint32_t)g_padMacroInterval;
        int states = (g_padMacroMode == 1) ? 2 : 4;
        g_padMacroStep = (g_padMacroStep + 1) % states;
    }
    // step 0 = no button, 1 = Cross, 2 = no button, 3 = Circle
    int16_t cross = 0, circle = 0;
    if (g_padMacroMode == 1) cross = (g_padMacroStep == 1) ? 255 : 0;
    else {
        if (g_padMacroStep == 1) cross = 255;
        else if (g_padMacroStep == 3) circle = 255;
    }
    setBtn("ButtonCross", cross);
    setBtn("ButtonCircle", circle);
}
void ApplyMouseOverrides() {
    if (g_mouseLeftOverride < 0 && g_mouseRightOverride < 0 && !g_mouseMoveOverride) return;
    uintptr_t base = SymRelocated("?NewMouseControllerState@CPad@@2VCMouseControllerState@@A");
    if (!base) base = SymRelocated("CPad::NewMouseControllerState");
    if (!base) return;
    int off = FieldOffset("CMouseControllerState", "m_bLeftButton", 0);
    if (g_mouseLeftOverride >= 0) WriteAt<uint8_t>(base + (uintptr_t)off, (uint8_t)(g_mouseLeftOverride ? 1 : 0));
    if (g_mouseRightOverride >= 0) WriteAt<uint8_t>(base + (uintptr_t)off + 1, (uint8_t)(g_mouseRightOverride ? 1 : 0));
    if (g_mouseMoveOverride) {
        int am = FieldOffset("CMouseControllerState", "m_AmountMoved", 12);
        if (am < 0) am = 12;
        WriteAt<float>(base + (uintptr_t)am + 0, g_mouseMoveX);
        WriteAt<float>(base + (uintptr_t)am + 4, g_mouseMoveY);
    }
}
void __fastcall PadUpdateHook() {
    ApplyKeyOverridesToTemp();
    memcpy((void*)g_padUpdateAddr, g_padOriginal, sizeof(g_padOriginal));
    ((void (__cdecl*)())g_padUpdateAddr)();
    PadWriteJump();
    ApplyPadOverrides();
    ApplyPadMacro();
    ApplyMouseOverrides();
}
void InstallPadHook() {
    if (g_padHookInstalled) return;
    g_padUpdateAddr = SymRelocated("?UpdatePads@CPad@@SAXXZ");
    if (!g_padUpdateAddr) return;
    DWORD old = 0;
    if (!VirtualProtect((void*)g_padUpdateAddr, 14, PAGE_EXECUTE_READWRITE, &old)) return;
    memcpy(g_padOriginal, (void*)g_padUpdateAddr, sizeof(g_padOriginal));
    PadWriteJump();
    g_padHookInstalled = true;
    for (int i = 0; i < kPadFieldCount; ++i)
        g_padFieldOff[i] = FieldOffset("CControllerState", kPadFields[i].name, kPadFields[i].fallback);
    Log("pad: override hook installed at 0x%llX", (unsigned long long)g_padUpdateAddr);
}

uintptr_t PadPtr() {
    static auto get = reinterpret_cast<uintptr_t(__fastcall*)(int)>(SymRelocated("?GetPad@CPad@@SAPEAV1@H@Z"));
    return get ? get(0) : 0;
}

std::string PadStateJson() {
    uintptr_t pad = PadPtr();
    if (!pad) return ErrJson("GetPad(0) unavailable");
    auto off = [](const char* f, int fb) { return FieldOffset("CControllerState", f, fb); };
    auto offp = [](const char* f, int fb) { return FieldOffset("CPad", f, fb); };
    std::ostringstream o;
    o << "{\"ok\":true,\"pad\":{\"mode\":" << (int)ReadAt<int16_t>(pad + (uintptr_t)offp("Mode", 266))
      << ",\"disable_controls\":" << (int)ReadAt<int16_t>(pad + (uintptr_t)offp("DisablePlayerControls", 270))
      << ",\"new\":{";
    static const char* const fields[] = {
        "LeftStickX", "LeftStickY", "RightStickX", "RightStickY", "LeftShoulder1", "LeftShoulder2",
        "RightShoulder1", "RightShoulder2", "DPadUp", "DPadDown", "DPadLeft", "DPadRight", "Start", "Select",
        "ButtonSquare", "ButtonTriangle", "ButtonCross", "ButtonCircle", "ShockButtonL", "ShockButtonR",
        "m_bChatIndicated", "m_bPedWalk", "m_bVehicleMouseLook", "m_bRadioTrackSkip"};
    for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); ++i) {
        if (i) o << ",";
        int fo = off(fields[i], (int)i * 2);
        o << "\"" << fields[i] << "\":" << (int)ReadAt<int16_t>(pad + (uintptr_t)fo);
    }
    o << "},\"old\":{";
    int stride = ClassSize("CControllerState", 48);
    for (size_t i = 0; i < sizeof(fields) / sizeof(fields[0]); ++i) {
        if (i) o << ",";
        int fo = off(fields[i], (int)i * 2);
        o << "\"" << fields[i] << "\":" << (int)ReadAt<int16_t>(pad + (uintptr_t)stride + (uintptr_t)fo);
    }
    o << "}},\"keys\":{";
    uintptr_t nk = SymRelocated("?NewKeyState@CPad@@2VCKeyboardState@@A");
    uintptr_t ok = SymRelocated("?OldKeyState@CPad@@2VCKeyboardState@@A");
    int kenter = FieldOffset("CKeyboardState", "kENTER", 602);
    int kdown = FieldOffset("CKeyboardState", "kDOWN", 552);
    int kup = FieldOffset("CKeyboardState", "kUP", 550);
    int kleft = FieldOffset("CKeyboardState", "kLEFT", 554);
    int kright = FieldOffset("CKeyboardState", "kRIGHT", 556);
    int kesc = FieldOffset("CKeyboardState", "kESC", 536);
    o << "\"enter\":[" << (int)ReadAt<int16_t>(nk + (uintptr_t)kenter) << "," << (int)ReadAt<int16_t>(ok + (uintptr_t)kenter) << "]"
      << ",\"down\":[" << (int)ReadAt<int16_t>(nk + (uintptr_t)kdown) << "," << (int)ReadAt<int16_t>(ok + (uintptr_t)kdown) << "]"
      << ",\"up\":[" << (int)ReadAt<int16_t>(nk + (uintptr_t)kup) << "," << (int)ReadAt<int16_t>(ok + (uintptr_t)kup) << "]"
      << ",\"left\":[" << (int)ReadAt<int16_t>(nk + (uintptr_t)kleft) << "," << (int)ReadAt<int16_t>(ok + (uintptr_t)kleft) << "]"
      << ",\"right\":[" << (int)ReadAt<int16_t>(nk + (uintptr_t)kright) << "," << (int)ReadAt<int16_t>(ok + (uintptr_t)kright) << "]"
      << ",\"esc\":[" << (int)ReadAt<int16_t>(nk + (uintptr_t)kesc) << "," << (int)ReadAt<int16_t>(ok + (uintptr_t)kesc) << "]}}";
    return o.str();
}

std::string MenuScreenInfoJson(int screen) {
    if (screen < 0 || screen >= 56) return ErrJson("screen out of range");
    uintptr_t table = ScreensTable();
    if (!table) return ErrJson("aScreens table not found");
    return std::string("{\"ok\":true,\"info\":") + MenuScreenJson(table, screen, true) + "}";
}
std::string ScriptMenuSelectJson(int id, int item, bool accept = false) {
    uintptr_t inUseSym = SymRelocated("?MenuInUse@CMenuSystem@@2PAEA");
    uintptr_t numSym = SymRelocated("?MenuNumber@@3PAPEAVCSelectableMenu@@A");
    if (!inUseSym || !numSym) return ErrJson("CMenuSystem symbols not found");
    if (id < 0 || id >= 2) return ErrJson("script menu id out of range");
    if (ReadAt<uint8_t>(inUseSym + (uintptr_t)id) == 0) return ErrJson("script menu is not open");
    uintptr_t m = ReadAt<uintptr_t>(numSym + (uintptr_t)id * sizeof(uintptr_t));
    if (!m) return ErrJson("script menu pointer null");
    int total = (int)ReadAt<uint8_t>(m + (uintptr_t)FieldOffset("CSelectableMenu", "TotalItemsInThisMenu", 1014));
    if (item < 0 || item >= total) return ErrJson("script menu item out of range");
    int offSelected = FieldOffset("CSelectableMenu", "CurrentSelectedItem", 1045);
    int offOption = FieldOffset("CSelectableMenu", "CurrentOptionInUse", 1046);
    WriteAt<int8_t>(m + (uintptr_t)offSelected, (int8_t)item);
    WriteAt<int8_t>(m + (uintptr_t)offOption, accept ? (int8_t)item : (int8_t)-99);
    return ScriptMenuStateJson();
}

std::string RunHighLevelScript(const ScriptBuf& sb, std::vector<uint16_t> outs, int* condOut = nullptr) {
    ScriptResult r = RunScriptBytes(sb.code, false);
    if (!r.ok) return ErrJson(r.error);
    std::ostringstream o;
    o << "{\"ok\":true,\"cond\":" << (r.cond ? "true" : "false");
    for (size_t i = 0; i < outs.size(); ++i)
        o << ",\"out" << i << "\":" << r.locals[outs[i]];
    o << "}";
    if (condOut) *condOut = r.cond ? 1 : 0;
    return o.str();
}



void ReadWeaponAmmo(void* ped, int& type, int& clip, int& total) {
    type = clip = total = 0;
    if (!ped) return;
    int curSlot = (int)(int8_t)ReadAt<int8_t>((uintptr_t)ped + (uintptr_t)FieldOffset("CPed", "m_nCurrentWeapon", 2260));
    int slotsOff = FieldOffset("CPed", "m_WeaponSlots", 1832);
    int wStride = ClassSize("CWeapon", 32);
    if (curSlot >= 0 && curSlot < 13) {
        uintptr_t w = (uintptr_t)ped + (uintptr_t)slotsOff + (uintptr_t)curSlot * (uintptr_t)wStride;
        type = (int)ReadAt<int32_t>(w + (uintptr_t)FieldOffset("CWeapon", "m_eWeaponType", 0));
        clip = ReadAt<int32_t>(w + (uintptr_t)FieldOffset("CWeapon", "m_nAmmoInClip", 8));
        total = ReadAt<int32_t>(w + (uintptr_t)FieldOffset("CWeapon", "m_nAmmoTotal", 12));
    }
}

std::string AnimActiveJson(const std::map<std::string, std::string>& args) {
    auto itB = args.find("block"), itN = args.find("name");
    std::string block = itB == args.end() ? "ped" : itB->second;
    std::string name = itN == args.end() ? "" : itN->second;
    if (name.empty()) return ErrJson("anim_active needs name=");
    void* p = FindPlayerPedFn();
    if (!p) return ErrJson("no player");
    void* clump = ReadAt<void*>((uintptr_t)p + (uintptr_t)FieldOffset("CEntity", "m_pRwObject", 32));
    if (!clump) return ErrJson("player has no clump");
    static auto getIdx = reinterpret_cast<int(__fastcall*)(const char*)>(SymRelocated("?GetAnimationBlockIndex@CAnimManager@@SAHPEBD@Z"));
    static auto getAnim = reinterpret_cast<void*(__fastcall*)(const char*, const void*)>(SymRelocated("?GetAnimation@CAnimManager@@SAPEAVCAnimBlendHierarchy@@PEBDPEBVCAnimBlock@@@Z"));
    uintptr_t blocksBase = SymRelocated("CAnimManager::ms_aAnimBlocks");
    if (!getIdx || !getAnim || !blocksBase) return ErrJson("animation symbols not found");
    int idx = getIdx(block.c_str());
    if (idx < 0) return ErrJson("animation block not registered");
    int strideB = ClassSize("CAnimBlock", 32);
    void* h = getAnim(name.c_str(), (void*)(blocksBase + (uintptr_t)idx * (uintptr_t)strideB));
    if (!h) return std::string("{\"ok\":true,\"found\":false,\"exists\":false,\"block\":\"") + JsonEscape(block) + "\",\"name\":\"" + JsonEscape(name) + "\"}";
    static auto first = reinterpret_cast<void*(*)(void*)>(SymRelocated("?RpAnimBlendClumpGetFirstAssociation@@YAPEAVCAnimBlendAssociation@@PEAURpClump@@@Z"));
    static auto next = reinterpret_cast<void*(*)(void*)>(SymRelocated("?RpAnimBlendGetNextAssociation@@YAPEAVCAnimBlendAssociation@@PEAV1@@Z"));
    bool found = false; float blend = 0.0f, delta = 0.0f, t = 0.0f; int total = 0;
    if (first && next) {
        for (void* a = first(clump); a; a = next(a)) {
            ++total;
            uintptr_t ah = ReadAt<uintptr_t>((uintptr_t)a + (uintptr_t)FieldOffset("CAnimBlendAssociation", "m_pAnimBlendHierarchy", 40));
            if (ah == (uintptr_t)h) {
                found = true;
                float ba = ReadAt<float>((uintptr_t)a + (uintptr_t)FieldOffset("CAnimBlendAssociation", "m_fBlendAmount", 48));
                float bd = ReadAt<float>((uintptr_t)a + (uintptr_t)FieldOffset("CAnimBlendAssociation", "m_fBlendDelta", 52));
                float ct = ReadAt<float>((uintptr_t)a + (uintptr_t)FieldOffset("CAnimBlendAssociation", "m_fCurrentTime", 56));
                if (ba > blend) blend = ba, delta = bd, t = ct;
            }
        }
    }
    std::ostringstream o;
    o << "{\"ok\":true,\"found\":" << (found ? "true" : "false") << ",\"exists\":true,\"active\":"
      << ((found && blend > 0.01f) ? "true" : "false")
      << ",\"block\":\"" << JsonEscape(block) << "\",\"name\":\"" << JsonEscape(name)
      << "\",\"blend\":" << JsonNum(blend) << ",\"delta\":" << JsonNum(delta)
      << ",\"time\":" << JsonNum(t) << ",\"associations\":" << total << "}";
    return o.str();
}

uintptr_t TheCameraPtr() { return SymRelocated("?TheCamera@@3VCCamera@@A"); }

uintptr_t ActiveCamPtr() {
    uintptr_t cam = TheCameraPtr();
    if (!cam) return 0;
    int active = (int)ReadAt<uint8_t>(cam + (uintptr_t)FieldOffset("CCamera", "ActiveCam", 97));
    int camsBase = FieldOffset("CCamera", "Cams", 384);
    if (active < 0 || active >= 4) active = 0;
    return cam + (uintptr_t)camsBase + (uintptr_t)active * (uintptr_t)ClassSize("CCam", 576);
}

std::string CameraSetJson(const std::map<std::string, std::string>& args) {
    uintptr_t cc = ActiveCamPtr();
    if (!cc) return ErrJson("camera not found");
    auto it = args.find("mode");
    if (it != args.end()) WriteAt<int32_t>(cc + (uintptr_t)FieldOffset("CCam", "Mode", 12), atoi(it->second.c_str()));
    auto getf = [&](const char* k) -> float {
        auto i = args.find(k);
        return i == args.end() ? 0.0f : (float)atof(i->second.c_str());
    };
    if (args.count("fx") || args.count("fy") || args.count("fz")) {
        uintptr_t f = cc + (uintptr_t)FieldOffset("CCam", "Front", 388);
        WriteAt<float>(f + 0, getf("fx")); WriteAt<float>(f + 4, getf("fy")); WriteAt<float>(f + 8, getf("fz"));
    }
    if (args.count("sx") || args.count("sy") || args.count("sz")) {
        uintptr_t f = cc + (uintptr_t)FieldOffset("CCam", "Source", 400);
        WriteAt<float>(f + 0, getf("sx")); WriteAt<float>(f + 4, getf("sy")); WriteAt<float>(f + 8, getf("sz"));
    }
    int mode = ReadAt<int32_t>(cc + (uintptr_t)FieldOffset("CCam", "Mode", 12));
    int ll = ReadAt<uint8_t>(cc + (uintptr_t)FieldOffset("CCam", "LookingLeft", 8));
    int lr = ReadAt<uint8_t>(cc + (uintptr_t)FieldOffset("CCam", "LookingRight", 9));
    return std::string("{\"ok\":true,\"mode\":") + std::to_string(mode) + ",\"looking_left\":" + std::to_string(ll) +
           ",\"looking_right\":" + std::to_string(lr) + "}";
}

std::string DriveByDriverJson(const std::map<std::string, std::string>& args) {
    void* p = FindPlayerPedFn();
    if (!p) return ErrJson("no player");
    uintptr_t v = ReadAt<uintptr_t>((uintptr_t)p + (uintptr_t)FieldOffset("CPed", "m_pMyVehicle", 1792));
    if (!v) return ErrJson("player is not in a vehicle");
    if (ReadAt<uintptr_t>(v + (uintptr_t)FieldOffset("CVehicle", "pDriver", 1432)) != (uintptr_t)p)
        return ErrJson("player is not the driver");
    std::string side = "left";
    auto it = args.find("side");
    if (it != args.end()) side = it->second;
    uintptr_t pad = PadPtr();
    uintptr_t cc = ActiveCamPtr();
    if (!pad || !cc) return ErrJson("pad or camera unavailable");
    int newOff = FieldOffset("CPad", "NewState", 0);
    int offCircle = FieldOffset("CControllerState", "ButtonCircle", 34);
    int offL2 = FieldOffset("CControllerState", "LeftShoulder2", 10);
    int offR2 = FieldOffset("CControllerState", "RightShoulder2", 14);
    int16_t oldCircle = ReadAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offCircle);
    int16_t oldL2 = ReadAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offL2);
    int16_t oldR2 = ReadAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offR2);
    int offLL = FieldOffset("CCam", "LookingLeft", 8), offLR = FieldOffset("CCam", "LookingRight", 9);
    uint8_t oldLL = ReadAt<uint8_t>(cc + (uintptr_t)offLL), oldLR = ReadAt<uint8_t>(cc + (uintptr_t)offLR);
    WriteAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offCircle, 255);
    bool left = side != "right";
    WriteAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offL2, left ? 255 : 0);
    WriteAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offR2, left ? 0 : 255);
    WriteAt<uint8_t>(cc + (uintptr_t)offLL, left ? 1 : 0);
    WriteAt<uint8_t>(cc + (uintptr_t)offLR, left ? 0 : 1);
    int type0, clip0, total0, type1, clip1, total1;
    ReadWeaponAmmo(p, type0, clip0, total0);
    static auto shoot = reinterpret_cast<void(__fastcall*)(void*)>(SymRelocated("?DoDriveByShootings@CVehicle@@QEAAXXZ"));
    if (!shoot) { WriteAt<uint8_t>(cc + (uintptr_t)offLL, oldLL); WriteAt<uint8_t>(cc + (uintptr_t)offLR, oldLR); return ErrJson("DoDriveByShootings symbol not found"); }
    shoot((void*)v);
    ReadWeaponAmmo(p, type1, clip1, total1);
    WriteAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offCircle, oldCircle);
    WriteAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offL2, oldL2);
    WriteAt<int16_t>(pad + (uintptr_t)newOff + (uintptr_t)offR2, oldR2);
    WriteAt<uint8_t>(cc + (uintptr_t)offLL, oldLL);
    WriteAt<uint8_t>(cc + (uintptr_t)offLR, oldLR);
    std::ostringstream o;
    o << "{\"ok\":true,\"side\":\"" << JsonEscape(side) << "\",\"weapon\":" << type1
      << ",\"clip_before\":" << clip0 << ",\"clip_after\":" << clip1
      << ",\"total_before\":" << total0 << ",\"total_after\":" << total1 << "}";
    return o.str();
}

std::string DriveByTaskFireJson(const std::map<std::string, std::string>& args) {
    void* p = FindPlayerPedFn();
    if (!p) return ErrJson("no player");
    uintptr_t intel = ReadAt<uintptr_t>((uintptr_t)p + (uintptr_t)FieldOffset("CPed", "m_pPedIntelligence", 1392));
    if (!intel) return ErrJson("player has no intelligence");
    uintptr_t taskMgr = intel + (uintptr_t)FieldOffset("CPedIntelligence", "m_taskManager", 8);
    static auto findTask = reinterpret_cast<void*(__fastcall*)(void*, int)>(SymRelocated("?FindActiveTaskByType@CTaskManager@@QEBAPEAVCTask@@H@Z"));
    if (!findTask) return ErrJson("FindActiveTaskByType symbol not found");
    void* task = findTask((void*)taskMgr, 1022);
    if (!task) return ErrJson("no active drive-by task");
    void* wi = ReadAt<void*>((uintptr_t)task + (uintptr_t)FieldOffset("CTaskSimpleGangDriveBy", "m_pWeaponInfo", 64));
    static auto fire = reinterpret_cast<void(__fastcall*)(void*, void*)>(SymRelocated("?FireGun@CTaskSimpleGangDriveBy@@QEAAXPEAVCPed@@@Z"));
    if (!fire) return ErrJson("FireGun symbol not found");
    uintptr_t cc = ActiveCamPtr();
    int oldMode = -1; float oldFx = 0, oldFy = 0, oldFz = 0;
    if (cc) {
        int offMode = FieldOffset("CCam", "Mode", 12);
        int offFront = FieldOffset("CCam", "Front", 388);
        oldMode = ReadAt<int32_t>(cc + (uintptr_t)offMode);
        oldFx = ReadAt<float>(cc + (uintptr_t)offFront);
        oldFy = ReadAt<float>(cc + (uintptr_t)offFront + 4);
        oldFz = ReadAt<float>(cc + (uintptr_t)offFront + 8);
        auto getf = [&](const char* k, float def) -> float { auto i = args.find(k); return i == args.end() ? def : (float)atof(i->second.c_str()); };
        WriteAt<int32_t>(cc + (uintptr_t)offMode, 55);
        WriteAt<float>(cc + (uintptr_t)offFront, getf("fx", 1.0f));
        WriteAt<float>(cc + (uintptr_t)offFront + 4, getf("fy", 0.0f));
        WriteAt<float>(cc + (uintptr_t)offFront + 8, getf("fz", 0.0f));
    }
    int type0, clip0, total0, type1, clip1, total1;
    ReadWeaponAmmo(p, type0, clip0, total0);
    fire(task, p);
    ReadWeaponAmmo(p, type1, clip1, total1);
    std::ostringstream o;
    o << "{\"ok\":true,\"task\":\"" << [&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)(uintptr_t)task); return std::string(b); }()
      << "\",\"weapon\":\"" << [&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)(uintptr_t)wi); return std::string(b); }()
      << "\",\"weapon_info_set\":" << (wi ? "true" : "false")
      << ",\"clip_before\":" << clip0 << ",\"clip_after\":" << clip1
      << ",\"total_before\":" << total0 << ",\"total_after\":" << total1 << "}";
    return o.str();
}
std::string DriveByTaskStepJson(const std::map<std::string, std::string>& args) {
    void* p = FindPlayerPedFn();
    if (!p) return ErrJson("no player");
    uintptr_t intel = ReadAt<uintptr_t>((uintptr_t)p + (uintptr_t)FieldOffset("CPed", "m_pPedIntelligence", 1392));
    if (!intel) return ErrJson("player has no intelligence");
    uintptr_t taskMgr = intel + (uintptr_t)FieldOffset("CPedIntelligence", "m_taskManager", 8);
    static auto findTask = reinterpret_cast<void*(__fastcall*)(void*, int)>(SymRelocated("?FindActiveTaskByType@CTaskManager@@QEBAPEAVCTask@@H@Z"));
    if (!findTask) return ErrJson("FindActiveTaskByType symbol not found");
    void* task = findTask((void*)taskMgr, 1022);
    if (!task) return ErrJson("no active drive-by task");
    uintptr_t cc = ActiveCamPtr();
    int mode = -1;
    if (cc) {
        int offMode = FieldOffset("CCam", "Mode", 12);
        int offFront = FieldOffset("CCam", "Front", 388);
        auto getf = [&](const char* k, float def) -> float { auto i = args.find(k); return i == args.end() ? def : (float)atof(i->second.c_str()); };
        WriteAt<int32_t>(cc + (uintptr_t)offMode, 55);
        WriteAt<float>(cc + (uintptr_t)offFront, getf("fx", 1.0f));
        WriteAt<float>(cc + (uintptr_t)offFront + 4, getf("fy", 0.0f));
        WriteAt<float>(cc + (uintptr_t)offFront + 8, getf("fz", 0.0f));
        mode = ReadAt<int32_t>(cc + (uintptr_t)offMode);
    }
    static auto process = reinterpret_cast<uint8_t(__fastcall*)(void*, void*)>(SymRelocated("?ProcessPed@CTaskSimpleGangDriveBy@@UEAA_NPEAVCPed@@@Z"));
    if (!process) return ErrJson("ProcessPed symbol not found");
    uint8_t r = process(task, p);
    std::ostringstream o;
    o << "{\"ok\":true,\"process_ret\":" << (int)r << ",\"camera_mode\":" << mode << "}";
    return o.str();
}

std::string ScriptGlobalJson(const std::map<std::string, std::string>& args) {
    uintptr_t space = SymRelocated("?ScriptSpace@CTheScripts@@2PAEA");
    if (!space) return ErrJson("ScriptSpace symbol not found");
    auto it = args.find("index");
    if (it == args.end()) return ErrJson("script_global needs index=");
    char* end = nullptr;
    long idx = strtol(it->second.c_str(), &end, 0);
    if (end == it->second.c_str() || idx < 0 || idx > 0x400000) return ErrJson("bad script_global index");
    uintptr_t at = space + (uintptr_t)idx;
    auto vit = args.find("value");
    if (vit != args.end()) {
        int32_t v = (int32_t)strtol(vit->second.c_str(), nullptr, 0);
        WriteAt<int32_t>(at, v);
    }
    auto fit = args.find("fvalue");
    if (fit != args.end()) {
        float v = (float)atof(fit->second.c_str());
        WriteAt<float>(at, v);
    }
    auto tit = args.find("text");
    if (tit != args.end()) {
        const std::string& text = tit->second;
        for (int i = 0; i < 8; ++i) {
            char c = i < (int)text.size() ? text[(size_t)i] : '\0';
            WriteAt<char>(at + (uintptr_t)i, c);
        }
    }
    int32_t v = ReadAt<int32_t>(at);
    float f = ReadAt<float>(at);
    char text[16] = {};
    for (int i = 0; i < 8; ++i) text[i] = ReadAt<char>(at + (uintptr_t)i);
    std::ostringstream o;
    o << "{\"ok\":true,\"index\":" << idx << ",\"address\":\"" << [&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)at); return std::string(b); }()
      << "\",\"int\":" << v << ",\"float\":" << JsonNum(f) << ",\"text\":" << JsonStr(std::string(text)) << "}";
    return o.str();
}
std::string HandleCommand(const std::string& request) {
    std::istringstream iss(request);
    std::string cmd;
    if (!(iss >> cmd)) return ErrJson("empty command");
    std::map<std::string, std::string> args;
    std::string tok;
    while (iss >> tok) {
        size_t eq = tok.find('=');
        if (eq != std::string::npos) args[tok.substr(0, eq)] = tok.substr(eq + 1);
    }
    auto arg = [&](const char* k, const char* def = "") -> std::string {
        auto it = args.find(k);
        return it == args.end() ? std::string(def) : it->second;
    };
    auto gi = [&](const char* k, int def = 0) -> int {
        auto it = args.find(k);
        if (it == args.end()) return def;
        return atoi(it->second.c_str());
    };
    auto gf = [&](const char* k, float def = 0.0f) -> float {
        auto it = args.find(k);
        if (it == args.end()) return def;
        return (float)atof(it->second.c_str());
    };

    if (cmd == "ping") return "{\"ok\":true,\"pong\":true,\"version\":\"" + std::string(kVersion) + "\"}";
    if (cmd == "info") {
        std::ostringstream o;
        o << "{\"ok\":true,\"version\":\"" << kVersion << "\",\"pid\":" << GetCurrentProcessId()
          << ",\"module_base\":" << JsonStr([&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)(uintptr_t)GetModuleHandleW(nullptr)); return std::string(b); }())
          << ",\"symbols\":" << g_symbols.size() << ",\"classes\":" << g_classSize.size()
          << ",\"sha256\":" << JsonStr(g_symbolSha) << ",\"layout\":" << JsonStr(g_layoutFile)
          << ",\"hwnd\":" << JsonStr([&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)(uintptr_t)g_gameHwnd); return std::string(b); }());
        o << ",\"symbol_files\":[";
        for (size_t i = 0; i < g_symbolFiles.size(); ++i) { if (i) o << ","; o << JsonStr(g_symbolFiles[i]); }
        o << "]}";
        return o.str();
    }
    if (cmd == "resolve") {
        std::string name = arg("name");
        uintptr_t a = SymRelocated(name.c_str());
        char b[32];
        snprintf(b, sizeof(b), "0x%llX", (unsigned long long)a);
        return std::string("{\"ok\":true,\"name\":") + JsonStr(name) + ",\"address\":" + JsonStr(b) + "}";
    }
    if (cmd == "layout") {
        std::string cls = arg("class"), field = arg("field");
        if (cls.empty() || field.empty()) return ErrJson("layout needs class and field");
        int off = FieldOffsetRec(cls, field, 0);
        if (off < 0) return ErrJson("field not found: " + cls + "::" + field);
        return std::string("{\"ok\":true,\"class\":") + JsonStr(cls) + ",\"field\":" + JsonStr(field) + ",\"offset\":" + std::to_string(off) + "}";
    }
    if (cmd == "key_set" || cmd == "key_clear") {
        InstallPadHook();
        uintptr_t temp = SymRelocated("?TempKeyState@CPad@@2VCKeyboardState@@A");
        if (!temp) return ErrJson("TempKeyState symbol not found");
        if (cmd == "key_clear") {
            for (int i = 0; i < g_keyCount; ++i) {
                if (g_keyOverrideOn[i] && g_keyFieldOff[i] >= 0) {
                    int16_t zero = 0;
                    memcpy((void*)(temp + (uintptr_t)g_keyFieldOff[i]), &zero, sizeof(zero));
                }
                g_keyOverrideOn[i] = 0;
            }
            return "{\"ok\":true,\"cleared\":true}";
        }
        std::string name = arg("key", "");
        if (name.empty()) name = arg("name", "");
        if (name.empty()) return ErrJson("key_set needs key=");
        int off = KeyFieldOffset(name);
        if (off < 0) return ErrJson("unknown key name");
        int idx = -1;
        for (int i = 0; i < g_keyCount; ++i) if (g_keyFieldOff[i] == off) { idx = i; break; }
        if (idx < 0) {
            if (g_keyCount >= 16) return ErrJson("too many key overrides");
            idx = g_keyCount++;
            g_keyFieldOff[idx] = off;
        }
        g_keyOverride[idx] = (int16_t)gi("value", 1);
        g_keyOverrideOn[idx] = 1;
        memcpy((void*)(temp + (uintptr_t)off), &g_keyOverride[idx], sizeof(int16_t));
        return "{\"ok\":true,\"key\":\"" + JsonEscape(name) + "\"}";
    }
    if (cmd == "menu_state") return MenuStateJson(true);
    if (cmd == "menu_screen_info") return MenuScreenInfoJson(gi("screen", -1));
    if (cmd == "pad_state") return PadStateJson();
    if (cmd == "mouse_set" || cmd == "mouse_clear") {
        InstallPadHook();
        if (cmd == "mouse_clear") {
            g_mouseLeftOverride = -1; g_mouseRightOverride = -1;
            g_mouseMoveOverride = false; g_mouseMoveX = 0.0f; g_mouseMoveY = 0.0f;
            return "{\"ok\":true,\"cleared\":true}";
        }
        if (args.count("left")) g_mouseLeftOverride = gi("left", 0) ? 1 : 0;
        if (args.count("right")) g_mouseRightOverride = gi("right", 0) ? 1 : 0;
        if (args.count("dx") || args.count("dy")) {
            g_mouseMoveOverride = true;
            g_mouseMoveX = gf("dx", 0.0f);
            g_mouseMoveY = gf("dy", 0.0f);
        }
        return std::string("{\"ok\":true,\"left\":") + std::to_string(g_mouseLeftOverride) + ",\"right\":" + std::to_string(g_mouseRightOverride) +
               ",\"dx\":" + JsonNum(g_mouseMoveX) + ",\"dy\":" + JsonNum(g_mouseMoveY) + ",\"move_override\":" + (g_mouseMoveOverride ? "true" : "false") + "}";
    }
    if (cmd == "pad_macro") {
        InstallPadHook();
        std::string mode = arg("mode", "stop");
        if (mode == "stop") {
            g_padMacroMode = 0;
            return "{\"ok\":true,\"stopped\":true}";
        }
        if (mode == "tap") g_padMacroMode = 1;
        else if (mode == "alt") g_padMacroMode = 2;
        else return ErrJson("pad_macro mode must be tap, alt or stop");
        g_padMacroInterval = gi("interval", 45);
        if (g_padMacroInterval < 10) g_padMacroInterval = 10;
        uint32_t duration = (uint32_t)gi("duration", 15000);
        g_padMacroStep = 0;
        g_padMacroNext = GetTickCount();
        g_padMacroEnd = g_padMacroNext + duration;
        return std::string("{\"ok\":true,\"mode\":\"") + mode + "\",\"interval\":" + std::to_string(g_padMacroInterval) +
               ",\"duration\":" + std::to_string(duration) + "}";
    }
    if (cmd == "pad_set" || cmd == "pad_clear") {
        uintptr_t pad = PadPtr();
        if (!pad) return ErrJson("GetPad(0) unavailable");
        InstallPadHook();
        int newOff = FieldOffset("CPad", "NewState", 0);
        if (cmd == "pad_clear") {
            for (int i = 0; i < kPadFieldCount; ++i) { g_padOverrideOn[i] = 0; g_padOverride[i] = 0; }
            // Let the next CPad::UpdatePads move the pressed NewState into OldState and clear NewState,
            // preserving the real JustUp edge for game code.
        } else {
            for (const auto& kv : args) {
                for (int i = 0; i < kPadFieldCount; ++i) {
                    if (kv.first == kPadFields[i].name) {
                        g_padOverride[i] = (int16_t)atoi(kv.second.c_str());
                        g_padOverrideOn[i] = 1;
                        break;
                    }
                }
            }
            // The hook applies the override right after the next CPad::UpdatePads. Applying it here
            // would make UpdatePads copy the override into OldState and lose the JustDown edge.
        }
        return PadStateJson();
    }
    if (cmd == "menu_input") {
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (!mgr) return ErrJson("FrontEndMenuManager symbol not found");
        static auto input = reinterpret_cast<void(__fastcall*)(void*, uint8_t, uint8_t, uint8_t, uint8_t, int8_t)>(
            SymRelocated("?ProcessUserInput@CMenuManager@@QEAAXEEEEC@Z"));
        if (!input) return ErrJson("ProcessUserInput symbol not found");
        int down = gi("down", 0), up = gi("up", 0), enter = gi("enter", 0), back = gi("back", 0), lr = gi("leftright", 0);
        input((void*)mgr, (uint8_t)down, (uint8_t)up, (uint8_t)enter, (uint8_t)back, (int8_t)lr);
        return MenuStateJson(true);
    }
    if (cmd == "menu_set_slot") {
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (!mgr) return ErrJson("FrontEndMenuManager symbol not found");
        int slot = gi("slot", -1);
        if (slot < 0 || slot > 1000) return ErrJson("menu_set_slot needs slot 0..1000");
        int offSlot = FieldOffset("CMenuManager", "m_nSaveSlotChosen", 7216);
        WriteAt<int32_t>(mgr + (uintptr_t)offSlot, slot);
        return MenuStateJson(false);
    }
    if (cmd == "menu_screens") return MenuScreensJson(gi("text", 1) != 0);
    if (cmd == "menu_text") {
        const char* text = TextGet(arg("key").c_str());
        return std::string("{\"ok\":true,\"text\":") + (text ? JsonStr(text) : "null") + "}";
    }
    if (cmd == "menu_open" || cmd == "menu_close") {
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (!mgr) return ErrJson("FrontEndMenuManager symbol not found");
        if (cmd == "menu_open") {
            WriteAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bWantsToOpenMenu", 47), 1);
            WriteAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bWantsToCloseMenu", 46), 0);
        } else {
            WriteAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bWantsToCloseMenu", 46), 1);
        }
        return MenuStateJson(false);
    }
    if (cmd == "menu_screen") {
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (!mgr) return ErrJson("FrontEndMenuManager symbol not found");
        if (ReadAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bMenuActive", 88)) == 0)
            return ErrJson("menu is not active");
        int screen = gi("screen", -1);
        if (screen < 0 || screen >= 56) return ErrJson("screen out of range");
        int option = gi("option", 0);
        int offScreen = FieldOffset("CMenuManager", "CurrentScreen", 473);
        int offPrev = FieldOffset("CMenuManager", "PreviousScreen", 474);
        int offOption = FieldOffset("CMenuManager", "CurrentOption", 80);
        static auto sw = reinterpret_cast<void(__fastcall*)(void*, int)>(SymRelocated("?SwitchToNewScreen@CMenuManager@@QEAAXC@Z"));
        if (screen == 0 || !sw) {
            WriteAt<int8_t>(mgr + (uintptr_t)offPrev, ReadAt<int8_t>(mgr + (uintptr_t)offScreen));
            WriteAt<int8_t>(mgr + (uintptr_t)offScreen, (int8_t)screen);
            WriteAt<int32_t>(mgr + (uintptr_t)offOption, 0);
        } else {
            sw((void*)mgr, screen);
        }
        if (option > 0) {
            WriteAt<int32_t>(mgr + (uintptr_t)offOption, option);
        }
        return MenuStateJson(false);
    }
    if (cmd == "menu_option") {
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (!mgr) return ErrJson("FrontEndMenuManager symbol not found");
        WriteAt<int32_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "CurrentOption", 80), gi("option", 0));
        return MenuStateJson(true);
    }
    if (cmd == "menu_show") {
        // Display a screen directly without running its transition/action side effects.
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (!mgr) return ErrJson("FrontEndMenuManager symbol not found");
        int screen = gi("screen", -1);
        if (screen < 0 || screen >= 56) return ErrJson("screen out of range");
        int offScreen = FieldOffset("CMenuManager", "CurrentScreen", 473);
        int offPrev = FieldOffset("CMenuManager", "PreviousScreen", 474);
        int offOption = FieldOffset("CMenuManager", "CurrentOption", 80);
        WriteAt<int8_t>(mgr + (uintptr_t)offPrev, ReadAt<int8_t>(mgr + (uintptr_t)offScreen));
        WriteAt<int8_t>(mgr + (uintptr_t)offScreen, (int8_t)screen);
        WriteAt<int32_t>(mgr + (uintptr_t)offOption, gi("option", 0));
        return MenuStateJson(false);
    }
    if (cmd == "garage_list") {
        uintptr_t arr = SymRelocated("?aGarages@CGarages@@2PAVCGarage@@A");
        uintptr_t numPtr = SymRelocated("?NumGarages@CGarages@@2IA");
        if (!arr || !numPtr) return ErrJson("CGarages symbols not found");
        int count = (int)ReadAt<uint16_t>(numPtr);
        int stride = ClassSize("CGarage", 248);
        auto off = [](const char* f, int fb) { return FieldOffset("CGarage", f, fb); };
        std::ostringstream o;
        o << "{\"ok\":true,\"count\":" << count << ",\"garages\":[";
        for (int i = 0; i < count && i < 50; ++i) {
            uintptr_t g = arr + (uintptr_t)i * (uintptr_t)stride;
            if (i) o << ",";
            float bx = ReadAt<float>(g + (uintptr_t)off("BaseX", 0));
            float by = ReadAt<float>(g + (uintptr_t)off("BaseY", 4));
            float bz = ReadAt<float>(g + (uintptr_t)off("BaseZ", 8));
            float minx = ReadAt<float>(g + (uintptr_t)off("MinX", 40));
            float maxx = ReadAt<float>(g + (uintptr_t)off("MaxX", 44));
            float miny = ReadAt<float>(g + (uintptr_t)off("MinY", 48));
            float maxy = ReadAt<float>(g + (uintptr_t)off("MaxY", 52));
            char nm[12] = {};
            int offName = off("Name", 72);
            for (int k = 0; k < 8; ++k) nm[k] = ReadAt<char>(g + (uintptr_t)offName + (uintptr_t)k);
            o << "{\"index\":" << i
              << ",\"type\":" << (int)ReadAt<uint8_t>(g + (uintptr_t)off("Type", 80))
              << ",\"state\":" << (int)ReadAt<uint8_t>(g + (uintptr_t)off("State", 81))
              << ",\"openness\":" << JsonNum(ReadAt<float>(g + (uintptr_t)off("Openness", 56)))
              << ",\"name\":" << JsonStr(std::string(nm))
              << ",\"base\":[" << JsonNum(bx) << "," << JsonNum(by) << "," << JsonNum(bz) << "]"
              << ",\"min\":[" << JsonNum(minx) << "," << JsonNum(miny) << "]"
              << ",\"max\":[" << JsonNum(maxx) << "," << JsonNum(maxy) << "]}";
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "vision_state") {
        uintptr_t nv = SymRelocated("?m_bNightVision@CPostEffects@@2_NA");
        uintptr_t ir = SymRelocated("?m_bInfraredVision@CPostEffects@@2_NA");
        uintptr_t hh = SymRelocated("?m_bHeatHazeFX@CPostEffects@@2_NA");
        if (!nv || !ir || !hh) return ErrJson("CPostEffects vision symbols not found");
        std::ostringstream o;
        o << "{\"ok\":true,\"night_vision\":" << (ReadAt<uint8_t>(nv) ? "true" : "false")
          << ",\"infrared_vision\":" << (ReadAt<uint8_t>(ir) ? "true" : "false")
          << ",\"heat_haze\":" << (ReadAt<uint8_t>(hh) ? "true" : "false") << "}";
        return o.str();
    }
    if (cmd == "timer_scale") {
        uintptr_t ts = SymRelocated("?ms_fTimeScale@CTimer@@2MA");
        if (!ts) return ErrJson("CTimer time scale symbol not found");
        if (args.count("set")) WriteAt<float>(ts, gf("set", 1.0f));
        float v = ReadAt<float>(ts);
        return std::string("{\"ok\":true,\"scale\":") + JsonNum(v) + "}";
    }
    if (cmd == "cheat_active") {
        int slot = gi("slot", -1);
        if (slot < 0 || slot >= 92) return ErrJson("cheat slot out of range");
        uintptr_t active = SymRelocated("?m_aCheatsActive@CCheat@@1PAEA");
        if (!active) return ErrJson("cheat active array symbol not found");
        if (args.count("set")) WriteAt<uint8_t>(active + (uintptr_t)slot, gi("set", 0) ? 1 : 0);
        bool isActive = ReadAt<uint8_t>(active + (uintptr_t)slot) != 0;
        return std::string("{\"ok\":true,\"slot\":") + std::to_string(slot) + ",\"active\":" + (isActive ? "true" : "false") + "}";
    }
    if (cmd == "radar_state") {
        uintptr_t traces = SymRelocated("?ms_RadarTrace@CRadar@@2PAUsRadarTrace@@A");
        uintptr_t legList = SymRelocated("?MapLegendList@CRadar@@2PAFA");
        uintptr_t legCount = SymRelocated("?MapLegendCounter@CRadar@@2GA");
        if (!traces) return ErrJson("ms_RadarTrace symbol not found");
        int stride = ClassSize("sRadarTrace", 48);
        std::ostringstream o;
        o << "{\"ok\":true,\"traces\":[";
        int first = 1, count = 0;
        for (int i = 0; i < 175; ++i) {
            uintptr_t t = traces + (uintptr_t)i * (uintptr_t)stride;
            uint8_t flags = ReadAt<uint8_t>(t + 41);
            uint8_t dispType = ReadAt<uint8_t>(t + 42);
            int sprite = (int)ReadAt<int8_t>(t + 40);
            int type = (dispType >> 2) & 0xF;
            int display = dispType & 3;
            bool tracking = (flags & 2) != 0;
            if (!tracking && type == 0 && sprite == 0) continue;
            if (!first) o << ","; first = 0; ++count;
            int ref = (int)ReadAt<uint16_t>(t + 20);
            o << "{\"index\":" << i << ",\"sprite\":" << sprite << ",\"type\":" << type
              << ",\"display\":" << display << ",\"tracking\":" << (tracking ? "true" : "false")
              << ",\"ref\":" << ref << ",\"colour\":" << ReadAt<uint32_t>(t + 0)
              << ",\"scale\":" << (int)ReadAt<int16_t>(t + 28)
              << ",\"x\":" << JsonNum(ReadAt<float>(t + 8)) << ",\"y\":" << JsonNum(ReadAt<float>(t + 12))
              << ",\"z\":" << JsonNum(ReadAt<float>(t + 16)) << "}";
        }
        o << "],\"count\":" << count;
        o << ",\"legend\":[";
        int lc = legCount ? (int)ReadAt<uint16_t>(legCount) : 0;
        for (int i = 0; i < lc && i < 175; ++i) { if (i) o << ","; o << (int)ReadAt<int16_t>(legList + (uintptr_t)i * 2); }
        o << "],\"legend_count\":" << lc;
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        bool displaying = false, prefLegend = false;
        uint8_t groups = 0;
        if (mgr) {
            displaying = ReadAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "DisplayingMap", 85)) != 0;
            prefLegend = ReadAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_PrefsShowLegend", 70)) != 0;
            groups = ReadAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bShowLegendGroup", 65));
        }
        o << ",\"displaying_map\":" << (displaying ? "true" : "false")
          << ",\"prefs_show_legend\":" << (prefLegend ? "true" : "false")
          << ",\"legend_groups\":[";
        for (int i = 0; i < 5; ++i) { if (i) o << ","; o << (int)ReadAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bShowLegendGroup", 65) + (uintptr_t)i); }
        o << "]";
        uintptr_t gangActive = SymRelocated("?bGangWarsActive@CGangWars@@2_NA");
        uintptr_t gangState = SymRelocated("?State@CGangWars@@2HA");
        uintptr_t gangBlip = SymRelocated("?RadarBlip@CGangWars@@2HA");
        uintptr_t zonesRevealed = SymRelocated("?ZonesRevealed@CTheZones@@2IA");
        o << ",\"gang_active\":" << ((gangActive && ReadAt<uint8_t>(gangActive)) ? "true" : "false")
          << ",\"gang_state\":" << (gangState ? ReadAt<int32_t>(gangState) : -1)
          << ",\"gang_radar_blip\":" << (gangBlip ? ReadAt<int32_t>(gangBlip) : -1)
          << ",\"zones_revealed\":" << (zonesRevealed ? ReadAt<uint32_t>(zonesRevealed) : 0)
          << "}";
        return o.str();
    }
    if (cmd == "radio_state") {
        uintptr_t rm = SymRelocated("?AERadioTrackManager@@3VCAERadioTrackManager@@A");
        uintptr_t um = SymRelocated("?AEUserRadioTrackManager@@3VCAEUserRadioTrackManager@@A");
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (!rm) return ErrJson("AERadioTrackManager symbol not found");
        auto f = [&](const char* field, int fb) { return FieldOffset("CAERadioTrackManager", field, fb); };
        int status = (int)ReadAt<int32_t>(rm + (uintptr_t)f("m_nRadioStatus", 104));
        int activeStation = (int)ReadAt<uint8_t>(rm + (uintptr_t)f("m_ActiveSettings", 196) + 37);
        int reqStation = (int)ReadAt<uint8_t>(rm + (uintptr_t)f("m_RequestedSettings", 136) + 37);
        int playingTrack = (int)ReadAt<int32_t>(rm + (uintptr_t)f("m_ActiveSettings", 196) + 20);
        int playingType = (int)ReadAt<uint8_t>(rm + (uintptr_t)f("m_ActiveSettings", 196) + 49);
        int playTime = (int)ReadAt<int32_t>(rm + (uintptr_t)f("m_ActiveSettings", 196) + 28);
        int trackLen = (int)ReadAt<int32_t>(rm + (uintptr_t)f("m_ActiveSettings", 196) + 32);
        int flags = (int)ReadAt<uint8_t>(rm + (uintptr_t)f("m_ActiveSettings", 196) + 36);
        int retuneStation = (int)ReadAt<int32_t>(rm + (uintptr_t)f("m_nRetuneStationID", 120));
        int lastVehicleStation = (int)ReadAt<int32_t>(rm + (uintptr_t)f("m_nLastVehicleStationID", 116));
        auto isOnFn = reinterpret_cast<uint8_t(__fastcall*)(void*)>(SymRelocated("?IsRadioOn@CAERadioTrackManager@@QEAEXZ"));
        auto isVehFn = reinterpret_cast<uint8_t(__fastcall*)(void*)>(SymRelocated("?IsVehicleRadioActive@CAERadioTrackManager@@QEAEXZ"));
        bool radioOn = isOnFn ? isOnFn((void*)rm) != 0 : false;
        bool vehicleRadio = isVehFn ? isVehFn((void*)rm) != 0 : false;
        int numTracks = 0, tracksLoaded = 0, initialised = 0, scanState = -1;
        std::string trackPathsJson;
        std::string decoderJson;
        int prefLast = -1;
        if (um) {
            numTracks = ReadAt<uint16_t>(um + 10);
            tracksLoaded = ReadAt<uint8_t>(um + 8);
            initialised = ReadAt<uint8_t>(um + 9);
            scanState = ReadAt<int32_t>(um + 32);
            std::ostringstream dj;
            for (int i = 0; i < 5; ++i) { if (i) dj << ","; dj << (ReadAt<uint8_t>(um + 12 + (uintptr_t)i) ? "true" : "false"); }
            decoderJson = dj.str();
            auto getPath = reinterpret_cast<char*(__fastcall*)(void*, int32_t)>(SymRelocated("?GetTrackPath@CAEUserRadioTrackManager@@QEAAPEADH@Z"));
            std::ostringstream pj;
            int lim = numTracks > 8 ? 8 : numTracks;
            for (int i = 0; i < lim; ++i) {
                if (i) pj << ",";
                std::string path;
                if (getPath) {
                    char* p = getPath((void*)um, i);
                    if (p) {
                        for (int k = 0; k < 512; ++k) { char c = p[k]; if (!c) break; path.push_back(c); }
                    }
                }
                pj << JsonStr(path);
            }
            trackPathsJson = pj.str();
        }
        if (mgr) prefLast = ReadAt<int32_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_PrefsLastUserTrackID", 180));
        uintptr_t sPtr = SymRelocated("?s_pVehicleAudioSettingsForRadio@CAEVehicleAudioEntity@@2PEAUtVehicleAudioSettings@@EA");
        bool radioSettingsSet = sPtr && ReadAt<uintptr_t>(sPtr) != 0;
        void* playerPed = FindPlayerPedFn();
        uintptr_t playerVeh = playerPed ? ReadAt<uintptr_t>((uintptr_t)playerPed + (uintptr_t)FieldOffset("CPed", "m_pMyVehicle", 1792)) : 0;
        bool playerDriven = false, vehAudioInit = false;
        if (playerVeh) {
            uintptr_t ea = playerVeh + (uintptr_t)FieldOffset("CVehicle", "m_VehicleAudioEntity", 400);
            vehAudioInit = ReadAt<uint8_t>(ea + 184) != 0;
            playerDriven = ReadAt<uint8_t>(ea + 185) != 0;
        }
        std::ostringstream rq, act;
        rq << "["; act << "[";
        for (int i = 0; i < 5; ++i) {
            if (i) { rq << ","; act << ","; }
            rq << (int)ReadAt<uint8_t>(rm + (uintptr_t)f("m_RequestedSettings", 136) + 44 + (uintptr_t)i);
            act << (int)ReadAt<uint8_t>(rm + (uintptr_t)f("m_ActiveSettings", 196) + 44 + (uintptr_t)i);
        }
        std::ostringstream rqid, actid;
        rqid << "["; actid << "[";
        for (int i = 0; i < 5; ++i) {
            if (i) { rqid << ","; actid << ","; }
            rqid << ReadAt<int32_t>(rm + (uintptr_t)f("m_RequestedSettings", 136) + (uintptr_t)i * 4);
            actid << ReadAt<int32_t>(rm + (uintptr_t)f("m_ActiveSettings", 196) + (uintptr_t)i * 4);
        }
        bool decoderOk = false; int trackInfoType0 = -1;
        if (um) {
            uintptr_t ti = ReadAt<uintptr_t>(um + 0);
            if (ti) trackInfoType0 = ReadAt<int32_t>(ti + 8);
            if (trackInfoType0 > 0 && trackInfoType0 < 5) decoderOk = ReadAt<uint8_t>(um + 12 + (uintptr_t)trackInfoType0) != 0;
        }
        std::ostringstream o;
        o << "{\"ok\":true,\"req_track_types\":" << rq.str() << "],\"act_track_types\":" << act.str() << "],\"req_track_ids\":" << rqid.str() << "],\"act_track_ids\":" << actid.str()
          << "],\"track_info_type0\":" << trackInfoType0 << ",\"decoder_ok\":" << (decoderOk ? "true" : "false")
          << ",\"station_id\":" << activeStation << ",\"requested_station\":" << reqStation
          << ",\"status\":" << status << ",\"radio_on\":" << (radioOn ? "true" : "false")
          << ",\"vehicle_radio\":" << (vehicleRadio ? "true" : "false")
          << ",\"retune_station\":" << retuneStation << ",\"last_vehicle_station\":" << lastVehicleStation
          << ",\"playing_track_id\":" << playingTrack << ",\"playing_track_type\":" << playingType
          << ",\"play_time\":" << playTime << ",\"track_length_ms\":" << trackLen << ",\"track_flags\":" << flags
          << ",\"vehicle_audio\":{\"settings_set\":" << (radioSettingsSet ? "true" : "false")
          << ",\"has_player_vehicle\":" << (playerVeh ? "true" : "false")
          << ",\"initialised\":" << (vehAudioInit ? "true" : "false")
          << ",\"player_driven\":" << (playerDriven ? "true" : "false") << "}"
          << ",\"user\":{\"num_tracks\":" << numTracks << ",\"tracks_loaded\":" << tracksLoaded
          << ",\"initialised\":" << initialised << ",\"scan_state\":" << scanState
          << ",\"decoders\":[" << decoderJson << "],\"pref_last_track\":" << prefLast
          << ",\"tracks\":[" << trackPathsJson << "]}}";
        return o.str();
    }
    if (cmd == "radio_action") {
        uintptr_t rm = SymRelocated("?AERadioTrackManager@@3VCAERadioTrackManager@@A");
        uintptr_t um = SymRelocated("?AEUserRadioTrackManager@@3VCAEUserRadioTrackManager@@A");
        if (!rm) return ErrJson("AERadioTrackManager symbol not found");
        std::string act = arg("action", "");
        if (act == "retune") {
            auto retune = reinterpret_cast<void(__fastcall*)(void*, int8_t)>(SymRelocated("?RetuneRadio@CAERadioTrackManager@@QEAAXC@Z"));
            if (!retune) return ErrJson("RetuneRadio symbol not found");
            int station = gi("station", 0);
            retune((void*)rm, (int8_t)station);
            return std::string("{\"ok\":true,\"retune\":") + std::to_string(station) + "}";
        }
        if (act == "reset_station") {
            int station = gi("station", 12);
            if (station < 0 || station >= 14) return ErrJson("station out of range");
            uintptr_t base = rm + (uintptr_t)FieldOffset("CAERadioTrackManager", "m_StationTrackingList", 256) + (uintptr_t)station * 44;
            for (int i = 0; i < 3; ++i) {
                WriteAt<int32_t>(base + (uintptr_t)i * 4, 0);
                WriteAt<int32_t>(base + 24 + (uintptr_t)i * 4, -1);
                WriteAt<uint8_t>(base + 36 + (uintptr_t)i, 6);
            }
            WriteAt<int32_t>(base + 12, -1);
            WriteAt<int32_t>(base + 16, -1);
            WriteAt<int32_t>(base + 20, -1);
            WriteAt<int8_t>(base + 39, -1);
            WriteAt<int8_t>(base + 40, -1);
            return std::string("{\"ok\":true,\"station\":") + std::to_string(station) + "}";
        }
        if (act == "vehicle_on") {
            void* ped = FindPlayerPedFn();
            uintptr_t veh = ped ? ReadAt<uintptr_t>((uintptr_t)ped + (uintptr_t)FieldOffset("CPed", "m_pMyVehicle", 1792)) : 0;
            if (!veh) return ErrJson("player not in vehicle");
            auto fn = reinterpret_cast<void(__fastcall*)(void*)>(SymRelocated("?TurnOnRadioForVehicle@CAEVehicleAudioEntity@@QEAAXXZ"));
            if (!fn) return ErrJson("TurnOnRadioForVehicle symbol not found");
            fn((void*)(veh + (uintptr_t)FieldOffset("CVehicle", "m_VehicleAudioEntity", 400)));
            return "{\"ok\":true}";
        }
        if (act == "scan") {
            if (!um) return ErrJson("AEUserRadioTrackManager symbol not found");
            auto start = reinterpret_cast<uint8_t(__fastcall*)(void*)>(SymRelocated("?startUtraxThread@CAEUserRadioTrackManager@@QEAA_NXZ"));
            if (!start) return ErrJson("startUtraxThread symbol not found");
            uint8_t finished = start((void*)um);
            return std::string("{\"ok\":true,\"finished\":") + (finished ? "true" : "false") + "}";
        }
        if (act == "load_tracks") {
            if (!um) return ErrJson("AEUserRadioTrackManager symbol not found");
            auto init = reinterpret_cast<uint8_t(__fastcall*)(void*)>(SymRelocated("?InitializeUtrax@CAEUserRadioTrackManager@@QEAA_NXZ"));
            if (!init) return ErrJson("InitializeUtrax symbol not found");
            uint8_t ok = init((void*)um);
            return std::string("{\"ok\":true,\"loaded\":") + (ok ? "true" : "false") + "}";
        }
        if (act == "set_user_track") {
            if (!um) return ErrJson("AEUserRadioTrackManager symbol not found");
            auto setTrack = reinterpret_cast<void(__fastcall*)(void*, int32_t)>(SymRelocated("?SetLastTrackID@CAEUserRadioTrackManager@@QEAAXH@Z"));
            if (!setTrack) return ErrJson("SetLastTrackID symbol not found");
            int id = gi("track", 0);
            setTrack((void*)um, id);
            return std::string("{\"ok\":true,\"track\":") + std::to_string(id) + "}";
        }
        if (act == "start_radio") {
            auto start = reinterpret_cast<void(__fastcall*)(void*, int8_t, int8_t, float, uint8_t)>(SymRelocated("?StartRadio@CAERadioTrackManager@@QEAAXCCME@Z"));
            if (!start) return ErrJson("StartRadio symbol not found");
            int station = gi("station", 12);
            start((void*)rm, (int8_t)station, 0, 1.0f, 0);
            return std::string("{\"ok\":true,\"start\":") + std::to_string(station) + "}";
        }
        if (act == "stop_radio") {
            auto stop = reinterpret_cast<void(__fastcall*)(void*, void*, uint8_t)>(SymRelocated("?StopRadio@CAERadioTrackManager@@QEAAXPEAUtVehicleAudioSettings@@E@Z"));
            if (!stop) return ErrJson("StopRadio symbol not found");
            stop((void*)rm, nullptr, 1);
            return "{\"ok\":true}";
        }
        return ErrJson("unknown radio_action");
    }
    if (cmd == "gang_state") {
        auto symI = [](const char* n, int fb) -> int { return SymRelocated(n) ? (int)SymRelocated(n) : 0; };
        auto readBoolAt = [](const char* n) -> bool { uintptr_t a = SymRelocated(n); return a && ReadAt<uint8_t>(a) != 0; };
        auto readI32At = [](const char* n, int fb=0) -> int { uintptr_t a = SymRelocated(n); return a ? ReadAt<int32_t>(a) : fb; };
        auto readU32At = [](const char* n, uint32_t fb=0) -> uint32_t { uintptr_t a = SymRelocated(n); return a ? ReadAt<uint32_t>(a) : fb; };
        auto readFAt = [](const char* n, float fb=0) -> float { uintptr_t a = SymRelocated(n); return a ? ReadAt<float>(a) : fb; };
        bool active = readBoolAt("?bGangWarsActive@CGangWars@@2_NA");
        int state = readI32At("?State@CGangWars@@2HA");
        int state2 = readI32At("?State2@CGangWars@@2HA");
        int gang1 = readI32At("?Gang1@CGangWars@@2HA");
        int gang2 = readI32At("?Gang2@CGangWars@@2HA");
        int ferocity = readI32At("?WarFerocity@CGangWars@@2HA");
        int radarBlip = readI32At("?RadarBlip@CGangWars@@2HA");
        uint32_t timeStarted = readU32At("?TimeStarted@CGangWars@@2IA");
        float prov = readFAt("?Provocation@CGangWars@@2MA");
        float timeNext = readFAt("?TimeTillNextAttack@CGangWars@@2MA");
        int fightTimer = readI32At("?FightTimer@CGangWars@@2HA");
        float terr = readFAt("?TerritoryUnderControlPercentage@CGangWars@@2MA");
        float diff = readFAt("?Difficulty@CGangWars@@2MA");
        int nspec = readI32At("?NumSpecificZones@CGangWars@@2HA");
        uintptr_t pzi = SymRelocated("?pZoneInfoToFightOver@CGangWars@@2PEAVCZoneInfo@@EA");
        uintptr_t pz = SymRelocated("?pZoneToFightOver@CGangWars@@2PEAVCZone@@EA");
        uintptr_t poa = SymRelocated("?PointOfAttack@CGangWars@@2VCVector@@A");
        uintptr_t nowSym = SymRelocated("?m_snTimeInMilliseconds@CTimer@@2IA");
        uint32_t nowMs = nowSym ? ReadAt<uint32_t>(nowSym) : 0;
        uintptr_t navArr = SymRelocated("?NavigationZoneArray@CTheZones@@2PAVCZone@@A");
        uintptr_t infoArr = SymRelocated("?ZoneInfoArray@CTheZones@@2PAVCZoneInfo@@A");
        uintptr_t navCntSym = SymRelocated("?TotalNumberOfNavigationZones@CTheZones@@2GA");
        uintptr_t infoCntSym = SymRelocated("?TotalNumberOfZoneInfos@CTheZones@@2GA");
        int navCnt = navCntSym ? ReadAt<uint16_t>(navCntSym) : 0;
        int infoCnt = infoCntSym ? ReadAt<uint16_t>(infoCntSym) : 0;
        int zonesOn = 0, zonesFlash = 0, zonesGangTotal = 0;
        std::ostringstream zlist;
        int zFirst = 1;
        if (navArr && infoArr) {
            for (int i = 0; i < navCnt; ++i) {
                uintptr_t z = navArr + (uintptr_t)i * 32;
                int infoIdx = ReadAt<uint16_t>(z + 28);
                if (infoIdx <= 0 || infoIdx >= infoCnt) continue;
                uintptr_t info = infoArr + (uintptr_t)infoIdx * 17;
                uint8_t b15 = ReadAt<uint8_t>(info + 15);
                int mode = (b15 >> 5) & 3;
                if (mode == 1) ++zonesOn; else if (mode == 2) ++zonesFlash;
                int16_t x1 = ReadAt<int16_t>(z + 16), y1 = ReadAt<int16_t>(z + 18);
                int16_t x2 = ReadAt<int16_t>(z + 22), y2 = ReadAt<int16_t>(z + 24);
                int g0 = ReadAt<uint8_t>(info + 0), g1 = ReadAt<uint8_t>(info + 1), g2 = ReadAt<uint8_t>(info + 2);
                bool gang = (g0 || g1 || g2);
                if (gang) ++zonesGangTotal;
                if (mode != 0 && gang && zFirst < 40) {
                    if (!zFirst) zlist << ",";
                    zFirst = 0;
                    zlist << "{\"nav\":" << i << ",\"info\":" << infoIdx << ",\"mode\":" << mode
                          << ",\"x1\":" << x1 << ",\"y1\":" << y1 << ",\"x2\":" << x2 << ",\"y2\":" << y2
                          << ",\"cx\":" << JsonNum((x1 + x2) * 0.5f) << ",\"cy\":" << JsonNum((y1 + y2) * 0.5f)
                          << ",\"gangs\":[" << g0 << "," << g1 << "," << g2 << "]"
                          << ",\"rgb\":[" << (int)ReadAt<uint8_t>(info + 11) << "," << (int)ReadAt<uint8_t>(info + 12)
                          << "," << (int)ReadAt<uint8_t>(info + 13) << "],\"alpha\":" << (int)ReadAt<uint8_t>(info + 14) << "}";
                }
            }
        }
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        int legendGroupGang = mgr ? ReadAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bShowLegendGroup", 65) + 4) : 0;
        uintptr_t zonesRevSym = SymRelocated("?ZonesRevealed@CTheZones@@2IA");
        std::ostringstream o;
        o << "{\"ok\":true,\"active\":" << (active ? "true" : "false")
          << ",\"state\":" << state << ",\"state2\":" << state2 << ",\"gang1\":" << gang1 << ",\"gang2\":" << gang2
          << ",\"war_ferocity\":" << ferocity << ",\"radar_blip\":" << radarBlip
          << ",\"time_started\":" << timeStarted << ",\"now_ms\":" << nowMs
          << ",\"provocation\":" << JsonNum(prov) << ",\"time_till_next_attack\":" << JsonNum(timeNext)
          << ",\"fight_timer\":" << fightTimer << ",\"territory_pct\":" << JsonNum(terr) << ",\"difficulty\":" << JsonNum(diff)
          << ",\"specific_zones\":" << nspec << ",\"legend_group_gang\":" << legendGroupGang
          << ",\"zones_on\":" << zonesOn << ",\"zones_flashing\":" << zonesFlash << ",\"zones_gang_total\":" << zonesGangTotal
          << ",\"nav_zones\":" << navCnt << ",\"zone_infos\":" << infoCnt
          << ",\"zones_revealed\":" << (zonesRevSym ? ReadAt<uint32_t>(zonesRevSym) : 0)
          << ",\"point_of_attack\":[";
        if (poa) o << JsonNum(ReadAt<float>(poa)) << "," << JsonNum(ReadAt<float>(poa + 4)) << "," << JsonNum(ReadAt<float>(poa + 8));
        o << "]";
        if (pz) { uintptr_t zp = ReadAt<uintptr_t>(pz); if (zp) o << ",\"fight_zone\":[\"" << [&]{ char b[9] = {}; for (int k = 0; k < 8; ++k) b[k] = ReadAt<char>(zp + 8 + (uintptr_t)k); return std::string(b); }() << "\"," << ReadAt<int16_t>(zp + 16) << "," << ReadAt<int16_t>(zp + 18) << "," << ReadAt<int16_t>(zp + 22) << "," << ReadAt<int16_t>(zp + 24) << "]"; }
        if (pzi) { uintptr_t ip = ReadAt<uintptr_t>(pzi); if (ip) o << ",\"fight_zone_info\":" << (int)((ip - infoArr) / 17); }
        o << ",\"active_zone_overlays\":[" << zlist.str() << "]}";
        return o.str();
    }
    if (cmd == "gang_action") {
        std::string act = arg("action", "");
        uintptr_t activeSym = SymRelocated("?bGangWarsActive@CGangWars@@2_NA");
        uintptr_t stateSym = SymRelocated("?State@CGangWars@@2HA");
        uintptr_t state2Sym = SymRelocated("?State2@CGangWars@@2HA");
        uintptr_t timeSym = SymRelocated("?TimeStarted@CGangWars@@2IA");
        uintptr_t fightTimerSym = SymRelocated("?FightTimer@CGangWars@@2HA");
        auto fillFn = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?FillZonesWithGangColours@CTheZones@@SAX_N@Z"));
        auto startOffFn = reinterpret_cast<void(__fastcall*)()>(SymRelocated("?StartOffensiveGangWar@CGangWars@@SAXXZ"));
        auto startDefFn = reinterpret_cast<void(__fastcall*)()>(SymRelocated("?StartDefensiveGangWar@CGangWars@@SAXXZ"));
        auto updateFn = reinterpret_cast<void(__fastcall*)()>(SymRelocated("?Update@CGangWars@@SAXXZ"));
        auto releasePedsFn = reinterpret_cast<int(__fastcall*)(bool, bool)>(SymRelocated("?ReleasePedsInAttackWave@CGangWars@@SAH_N_N@Z"));
        auto releaseCarsFn = reinterpret_cast<void(__fastcall*)()>(SymRelocated("?ReleaseCarsInAttackWave@CGangWars@@SAXXZ"));
        auto endFn = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?EndGangWar@CGangWars@@SAX_N@Z"));
        if (act == "overlay_on") {
            if (activeSym) WriteAt<uint8_t>(activeSym, 1);
            uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
            if (mgr) for (int i = 0; i < 5; ++i) WriteAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bShowLegendGroup", 65) + (uintptr_t)i, 1);
            uintptr_t rev = SymRelocated("?ZonesRevealed@CTheZones@@2IA");
            if (rev) WriteAt<uint32_t>(rev, 100);
            if (fillFn) fillFn(false);
            return "{\"ok\":true,\"action\":\"overlay_on\"}";
        }
        if (act == "overlay_off") {
            if (fillFn) fillFn(true);
            if (activeSym) WriteAt<uint8_t>(activeSym, 0);
            return "{\"ok\":true,\"action\":\"overlay_off\"}";
        }
        if (act == "active_on") { if (activeSym) WriteAt<uint8_t>(activeSym, 1); return "{\"ok\":true,\"action\":\"active_on\"}"; }
        if (act == "active_off") { if (activeSym) WriteAt<uint8_t>(activeSym, 0); return "{\"ok\":true,\"action\":\"active_off\"}"; }
        if (act == "fill_zones") { if (fillFn) fillFn(gi("off", 0) != 0); return "{\"ok\":true}"; }
        if (act == "start_offensive") { if (startOffFn) startOffFn(); return "{\"ok\":true,\"action\":\"start_offensive\"}"; }
        if (act == "start_defensive") { if (startDefFn) startDefFn(); return "{\"ok\":true,\"action\":\"start_defensive\"}"; }
        if (act == "update") { if (updateFn) updateFn(); return "{\"ok\":true,\"action\":\"update\"}"; }
        if (act == "release_wave") {
            int peds = releasePedsFn ? releasePedsFn(true, false) : 0;
            if (releaseCarsFn) releaseCarsFn();
            return std::string("{\"ok\":true,\"peds\":") + std::to_string(peds) + "}";
        }
        if (act == "end") { if (endFn) endFn(gi("wander", 0) != 0); return "{\"ok\":true}"; }
        if (act == "elapse") {
            uintptr_t nowSym = SymRelocated("?m_snTimeInMilliseconds@CTimer@@2IA");
            uint32_t nowMs = nowSym ? ReadAt<uint32_t>(nowSym) : 0;
            uint32_t val = (uint32_t)gi("value", 11000);
            if (timeSym) WriteAt<uint32_t>(timeSym, nowMs - val);
            return std::string("{\"ok\":true,\"now\":") + std::to_string(nowMs) + ",\"time_started\":" + std::to_string(nowMs - val) + "}";
        }
        if (act == "set_state") {
            if (stateSym && args.count("state")) WriteAt<int32_t>(stateSym, gi("state", 0));
            if (state2Sym && args.count("state2")) WriteAt<int32_t>(state2Sym, gi("state2", 0));
            if (fightTimerSym && args.count("fight_timer")) WriteAt<int32_t>(fightTimerSym, gi("fight_timer", 0));
            if (args.count("next_attack")) {
                uintptr_t na = SymRelocated("?TimeTillNextAttack@CGangWars@@2MA");
                if (na) WriteAt<float>(na, gf("next_attack", 0.0f));
            }
            return "{\"ok\":true}";
        }
        return ErrJson("unknown gang_action");
    }
    if (cmd == "radar_spawn_all") {
        void* pl = FindPlayerPedFn();
        float px = args.count("x") ? gf("x", 0.0f) : 0.0f;
        float py = args.count("y") ? gf("y", 0.0f) : 0.0f;
        float pz = args.count("z") ? gf("z", 0.0f) : 0.0f;
        if (!pl && !args.count("x")) return ErrJson("player not available");
        if (pl && !args.count("x")) {
            GetEntityPos(pl, px, py, pz, nullptr);
        }
        int spawned = 0, failed = 0;
        for (int sprite = 5; sprite <= 63; ++sprite) {
            int i = sprite - 5;
            float x = px - 54.0f + (float)(i % 10) * 12.0f;
            float y = py + 8.0f + (float)(i / 10) * 9.0f;
            ScriptBuf sb;
            sb.Op(680).F(x).F(y).F(pz + 1.0f).I(sprite).Out(0);
            ScriptResult r = RunScriptBytes(sb.code, false);
            if (r.ok) ++spawned; else ++failed;
        }
        ScriptBuf arrow;
        arrow.Op(394).F(px + 4.0f).F(py + 70.0f).F(pz + 1.0f).Out(0);
        ScriptResult ar = RunScriptBytes(arrow.code, false);
        std::ostringstream o;
        o << "{\"ok\":" << ((spawned == 59) ? "true" : "false") << ",\"spawned\":" << spawned
          << ",\"failed\":" << failed << ",\"arrow\":" << (ar.ok ? "true" : "false") << "}";
        return o.str();
    }
    if (cmd == "radar_legend_all") {
        uintptr_t legList = SymRelocated("?MapLegendList@CRadar@@2PAFA");
        uintptr_t legCount = SymRelocated("?MapLegendCounter@CRadar@@2GA");
        if (!legList || !legCount) return ErrJson("map legend symbols not found");
        std::vector<int16_t> entries;
        entries.push_back(3); // MAP_HERE
        for (int s = 5; s <= 63; ++s) entries.push_back((int16_t)s);
        for (int a = -1; a >= -5; --a) entries.push_back((int16_t)a);
        int n = (int)entries.size();
        for (int i = 0; i < 175; ++i) WriteAt<int16_t>(legList + (uintptr_t)i * 2, i < n ? entries[(size_t)i] : 0);
        WriteAt<uint16_t>(legCount, (uint16_t)n);
        uintptr_t mgr = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (mgr) {
            WriteAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_PrefsShowLegend", 70), 1);
            for (int i = 0; i < 5; ++i) WriteAt<uint8_t>(mgr + (uintptr_t)FieldOffset("CMenuManager", "m_bShowLegendGroup", 65) + (uintptr_t)i, 1);
        }
        return std::string("{\"ok\":true,\"legend_count\":") + std::to_string(n) + "}";
    }
    if (cmd == "radar_clear") {
        uintptr_t traces = SymRelocated("?ms_RadarTrace@CRadar@@2PAUsRadarTrace@@A");
        uintptr_t legList = SymRelocated("?MapLegendList@CRadar@@2PAFA");
        uintptr_t legCount = SymRelocated("?MapLegendCounter@CRadar@@2GA");
        if (!traces) return ErrJson("ms_RadarTrace symbol not found");
        int stride = ClassSize("sRadarTrace", 48);
        int cleared = 0;
        for (int i = 0; i < 175; ++i) {
            uintptr_t t = traces + (uintptr_t)i * (uintptr_t)stride;
            uint8_t flags = ReadAt<uint8_t>(t + 41);
            if ((flags & 2) != 0) {
                uint8_t nf = (uint8_t)(flags & ~2);
                WriteAt<uint8_t>(t + 41, nf);
                WriteAt<int8_t>(t + 40, 0);
                WriteAt<uint8_t>(t + 42, 0);
                WriteAt<uint32_t>(t + 0, 0);
                WriteAt<uint16_t>(t + 20, 0);
                ++cleared;
            }
        }
        if (legCount) WriteAt<uint16_t>(legCount, 0);
        if (legList) for (int i = 0; i < 175; ++i) WriteAt<int16_t>(legList + (uintptr_t)i * 2, 0);
        return std::string("{\"ok\":true,\"cleared\":") + std::to_string(cleared) + "}";
    }
    if (cmd == "body_state") {
        auto getStat = reinterpret_cast<float(__fastcall*)(uint16_t)>(SymRelocated("?GetStatValue@CStats@@SAMG@Z"));
        auto toLoad = reinterpret_cast<int(__fastcall*)()>(SymRelocated("?GetPlayerMotionGroupToLoad@CClothes@@SA?AW4AssocGroupId@@XZ"));
        auto defLoad = reinterpret_cast<int(__fastcall*)()>(SymRelocated("?GetDefaultPlayerMotionGroup@CClothes@@SA?AW4AssocGroupId@@XZ"));
        if (!getStat) return ErrJson("CStats GetStatValue symbol not found");
        uintptr_t players = SymRelocated("?Players@CWorld@@2PAVCPlayerInfo@@A");
        if (!players) players = SymRelocated("CWorld::Players");
        void* ped = FindPlayerPedFn();
        if (!ped || !players) return ErrJson("player not available");
        uintptr_t cl = ReadAt<uintptr_t>(players + (uintptr_t)FieldOffset("CPlayerInfo", "PlayerPedData", 8) + (uintptr_t)FieldOffset("CPlayerPedData", "m_pClothes", 8));
        float fatStat = getStat(21), muscleStat = getStat(23);
        float clothesFat = cl ? ReadAt<float>(cl + (uintptr_t)FieldOffset("CPedClothesDesc", "m_fatStat", 112)) : 0.0f;
        float clothesStrength = cl ? ReadAt<float>(cl + (uintptr_t)FieldOffset("CPedClothesDesc", "m_strengthStat", 116)) : 0.0f;
        int motion = (int)ReadAt<int32_t>((uintptr_t)ped + (uintptr_t)FieldOffset("CPed", "m_motionAnimGroup", 1568));
        int groupToLoad = toLoad ? toLoad() : -1;
        int defaultGroup = defLoad ? defLoad() : -1;
        const char* stage = "slim";
        if (groupToLoad == 55) stage = "fat"; else if (groupToLoad == 56) stage = "buff";
        float fatness = (fatStat - 200.0f) / 800.0f; if (fatness < 0.0f) fatness = 0.0f; if (fatness > 1.0f) fatness = 1.0f;
        float strength = muscleStat / 1000.0f; if (strength < 0.0f) strength = 0.0f; if (strength > 1.0f) strength = 1.0f;
        float normal = 1.0f - (fatness + strength); if (normal < 0.0f) normal = 0.0f;
        std::ostringstream o;
        o << "{\"ok\":true,\"fat\":" << JsonNum(fatStat) << ",\"muscle\":" << JsonNum(muscleStat)
          << ",\"clothes_fat\":" << JsonNum(clothesFat) << ",\"clothes_strength\":" << JsonNum(clothesStrength)
          << ",\"motion_group\":" << motion << ",\"group_to_load\":" << groupToLoad << ",\"default_group\":" << defaultGroup
          << ",\"stage\":\"" << stage << "\",\"fatness\":" << JsonNum(fatness) << ",\"strength_ratio\":" << JsonNum(strength)
          << ",\"normal\":" << JsonNum(normal) << "}";
        return o.str();
    }
    if (cmd == "body_rebuild") {
        auto rebuild = reinterpret_cast<void(__fastcall*)(void*, bool)>(SymRelocated("?RebuildPlayer@CClothes@@SAXPEAVCPlayerPed@@_N@Z"));
        void* ped = FindPlayerPedFn();
        if (!rebuild || !ped) return ErrJson("RebuildPlayer unavailable");
        rebuild(ped, false);
        return "{\"ok\":true}";
    }
    if (cmd == "stat_get" || cmd == "stat_set") {
        auto getStat = reinterpret_cast<float(__fastcall*)(uint16_t)>(SymRelocated("?GetStatValue@CStats@@SAMG@Z"));
        auto setStat = reinterpret_cast<void(__fastcall*)(uint16_t, float)>(SymRelocated("?SetStatValue@CStats@@SAXGM@Z"));
        if (!getStat || !setStat) return ErrJson("CStats symbols not found");
        int idx = gi("index", -1);
        if (idx < 0 || idx >= 400) return ErrJson("stat index out of range");
        if (cmd == "stat_set") setStat((uint16_t)idx, gf("value"));
        float v = getStat((uint16_t)idx);
        std::ostringstream o;
        o << "{\"ok\":true,\"index\":" << idx << ",\"value\":" << JsonNum(v) << "}";
        return o.str();
    }
    if (cmd == "script_global") return ScriptGlobalJson(args);
    if (cmd == "anim_active") return AnimActiveJson(args);
    if (cmd == "camera_set") return CameraSetJson(args);
    if (cmd == "camera_dir") {
        uintptr_t cc = ActiveCamPtr();
        if (!cc) return ErrJson("camera not found");
        uintptr_t f = cc + (uintptr_t)FieldOffset("CCam", "Front", 388);
        float fx = ReadAt<float>(f + 0), fy = ReadAt<float>(f + 4), fz = ReadAt<float>(f + 8);
        uintptr_t so = cc + (uintptr_t)FieldOffset("CCam", "Source", 400);
        float sx = ReadAt<float>(so + 0), sy = ReadAt<float>(so + 4), sz = ReadAt<float>(so + 8);
        std::ostringstream o;
        o << "{\"ok\":true,\"front\":[" << JsonNum(fx) << "," << JsonNum(fy) << "," << JsonNum(fz)
          << "],\"source\":[" << JsonNum(sx) << "," << JsonNum(sy) << "," << JsonNum(sz) << "]}";
        return o.str();
    }
    if (cmd == "driveby_driver") return DriveByDriverJson(args);
    if (cmd == "driveby_task_fire") return DriveByTaskFireJson(args);
    if (cmd == "driveby_task_step") return DriveByTaskStepJson(args);
    if (cmd == "script_menu_clear") {
        uintptr_t inUseSym = SymRelocated("?MenuInUse@CMenuSystem@@2PAEA");
        auto off = reinterpret_cast<void(__fastcall*)(uint8_t)>(SymRelocated("?SwitchOffMenu@CMenuSystem@@SAXE@Z"));
        int cleared = 0;
        if (inUseSym && off) {
            for (int id = 0; id < 2; ++id) {
                if (ReadAt<uint8_t>(inUseSym + (uintptr_t)id)) { off((uint8_t)id); ++cleared; }
            }
        }
        return std::string("{\"ok\":true,\"cleared\":") + std::to_string(cleared) + "}";
    }
    if (cmd == "script_menu_state") return ScriptMenuStateJson();
    if (cmd == "script_menu_select") {
        std::string ids = arg("id", "");
        int id = -1;
        if (!ids.empty()) id = gi("id", -1);
        else {
            uintptr_t inUseSym = SymRelocated("?MenuInUse@CMenuSystem@@2PAEA");
            for (int k = 0; k < 2 && inUseSym; ++k)
                if (ReadAt<uint8_t>(inUseSym + (uintptr_t)k)) { id = k; break; }
        }
        return ScriptMenuSelectJson(id, gi("item", 0), gi("accept", 0) != 0);
    }
    if (cmd == "entry_exits") {
        return EntryExitsJson(gi("limit", 0));
    }
    if (cmd == "interior_markers") {
        std::string scope = arg("scope", "exterior");
        int limit = gi("limit", 32);
        if (limit <= 0) limit = 32;
        if (limit > 32) limit = 32;
        auto all = ReadEntryExits();
        int want = gi("index", -1);
        if (want >= 0) {
            const EntryExitInfo* found = nullptr;
            for (const auto& e : all) if (e.index == want) { found = &e; break; }
            if (!found) return ErrJson("entry exit not found");
            bool atSpawn = arg("where", "exterior") == "spawn";
            MarkerSpec m;
            m.id = 0x70000000ull + (uint64_t)found->index;
            m.pos = atSpawn ? Vec3{found->spawnX, found->spawnY, found->spawnZ + 1.0f}
                            : Vec3{found->x, found->y, found->z + 1.0f};
            m.size = 2.0f; m.r = 255; m.g = 255; m.b = 0; m.a = 255;
            m.period = 1024; m.pulse = 1.0f; m.rot = 5; m.collision = false;
            g_markers.clear();
            g_markers.push_back(m);
            PlaceMarkersNow();
            if (g_gameHwnd) SetTimer(g_gameHwnd, kMarkerTimerId, 16, nullptr);
            std::ostringstream o;
            o << "{\"ok\":true,\"count\":1,\"indices\":[" << found->index << "],\"x\":" << JsonNum(m.pos.x)
              << ",\"y\":" << JsonNum(m.pos.y) << ",\"z\":" << JsonNum(m.pos.z) << ",\"where\":\""
              << (atSpawn ? "spawn" : "exterior") << "\",\"area\":" << (int)found->area << "}";
            return o.str();
        }
        Vec3 pp{0, 0, 0};
        if (void* pl = FindPlayerPedFn()) GetEntityPos(pl, pp.x, pp.y, pp.z, nullptr);
        std::vector<std::pair<float, EntryExitInfo>> cand;
        for (const auto& e : all) {
            bool exterior = (e.flags & 0x0004) != 0;
            bool interior = e.area != 0;
            if (scope == "exterior" && !exterior) continue;
            if (scope == "interior" && !interior) continue;
            float dx = e.x - pp.x, dy = e.y - pp.y;
            cand.push_back({dx * dx + dy * dy, e});
        }
        std::sort(cand.begin(), cand.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
        g_markers.clear();
        std::string indices;
        for (size_t i = 0; i < cand.size() && (int)i < limit; ++i) {
            const auto& e = cand[i].second;
            MarkerSpec m;
            m.id = 0x70000000ull + (uint64_t)e.index;
            m.pos = {e.x, e.y, e.z + 1.0f};
            m.size = 2.0f;
            m.r = 255; m.g = 255; m.b = 0; m.a = 255;
            m.period = 1024; m.pulse = 1.0f; m.rot = 5; m.collision = false;
            g_markers.push_back(m);
            if (!indices.empty()) indices += ",";
            indices += std::to_string(e.index);
        }
        PlaceMarkersNow();
        if (!g_markers.empty()) SetTimer(g_gameHwnd, kMarkerTimerId, 16, nullptr);
        return std::string("{\"ok\":true,\"count\":") + std::to_string(g_markers.size()) + ",\"indices\":[" + indices + "]}";
    }
    if (cmd == "clear_markers") {
        g_markers.clear();
        if (g_gameHwnd) KillTimer(g_gameHwnd, kMarkerTimerId);
        return "{\"ok\":true}";
    }
    if (cmd == "enter_interior") {
        void* pl = FindPlayerPedFn();
        int ph = GetPedRefFn(pl);
        if (!pl || ph < 0) return ErrJson("no player");
        int want = gi("index", -1);
        std::string title = arg("title");
        auto all = ReadEntryExits();
        const EntryExitInfo* found = nullptr;
        for (const auto& e : all) {
            if (want >= 0 && e.index == want) { found = &e; break; }
            if (want < 0 && !title.empty() && e.title == title && e.area != 0) { found = &e; break; }
        }
        if (!found) return ErrJson("entry exit not found");
        float x = found->spawnX, y = found->spawnY, z = found->spawnZ;
        ScriptBuf sb;
        sb.Op(0x00A1).I(ph).F(x).F(y).F(z - 1.0f);
        ScriptResult r = RunScriptBytes(sb.code, false);
        if (!r.ok) return ErrJson(r.error);
        if (found->spawnRot != 0.0f) {
            ScriptBuf sh;
            sh.Op(0x0173).I(ph).F(found->spawnRot);
            RunScriptBytes(sh.code, false);
        }
        int offArea = FieldOffset("CEntity", "m_areaCode", 67);
        WriteAt<uint8_t>((uintptr_t)pl + (uintptr_t)offArea, found->area);
        uintptr_t ca = SymRelocated("?currArea@CGame@@2HA");
        if (ca) WriteAt<int32_t>(ca, (int32_t)found->area);
        uintptr_t eeState = SymRelocated("CEntryExitManager::ms_exitEnterState");
        if (!eeState) eeState = SymRelocated("?ms_exitEnterState@CEntryExitManager@@0HA");
        if (eeState) WriteAt<int32_t>(eeState, 3);  // EE_JUST_ENTERED: do not re-trigger exit while on the spawn marker
        std::ostringstream o;
        o << "{\"ok\":true,\"index\":" << found->index << ",\"title\":" << JsonStr(found->title)
          << ",\"area\":" << (int)found->area << ",\"x\":" << JsonNum(x) << ",\"y\":" << JsonNum(y) << ",\"z\":" << JsonNum(z) << "}";
        return o.str();
    }
    if (cmd == "state") return StateJson();
    if (cmd == "weather_get") {
        auto rd16 = [](const char* sym) -> int {
            uintptr_t a = SymRelocated(sym);
            return a ? (int)ReadAt<int16_t>(a) : -999;
        };
        auto rdf = [](const char* sym) -> float {
            uintptr_t a = SymRelocated(sym);
            return a ? ReadAt<float>(a) : 0.0f;
        };
        std::ostringstream o;
        o << "{\"ok\":true,\"new_weather\":" << rd16("?NewWeatherType@CWeather@@2FA")
          << ",\"old_weather\":" << rd16("?OldWeatherType@CWeather@@2FA")
          << ",\"forced_weather\":" << rd16("?ForcedWeatherType@CWeather@@2FA")
          << ",\"region\":" << rd16("?WeatherRegion@CWeather@@2FA")
          << ",\"rain\":" << rdf("?Rain@CWeather@@2MA")
          << ",\"foggyness\":" << rdf("?Foggyness@CWeather@@2MA")
          << ",\"cloud_coverage\":" << rdf("?CloudCoverage@CWeather@@2MA") << "}";
        return o.str();
    }
    if (cmd == "fx_spawn") {
        std::string name = arg("name");
        if (name.empty()) return ErrJson("fx_spawn needs name=");
        float x = gf("x"), y = gf("y"), z = gf("z");
        uintptr_t gm = SymRelocated("?g_fxMan@@3VFxManager_c@@A");
        auto create = reinterpret_cast<void*(__fastcall*)(void*, const char*, void*, void*, uint8_t)>(
            SymRelocated("?CreateFxSystem@FxManager_c@@QEAAPEAVFxSystem_c@@PEBDPEAURwV3d@@PEAURwMatrixTag@@E@Z"));
        auto play = reinterpret_cast<void(__fastcall*)(void*)>(SymRelocated("?PlayAndKill@FxSystem_c@@QEAAXXZ"));
        if (!gm || !create) return ErrJson("fx manager symbols not resolved");
        float pos[3] = {x, y, z};
        void* sys = create((void*)gm, name.c_str(), pos, nullptr, 1);
        if (sys && play) play(sys);
        return std::string("{\"ok\":") + (sys ? "true" : "false") + ",\"system\":" + (sys ? "true" : "false") + "}";
    }
    if (cmd == "fire_spawn") {
        float x = gf("x"), y = gf("y"), z = gf("z"), size = gf("size", 0.8f);
        uintptr_t gm = SymRelocated("?gFireManager@@3VCFireManager@@A");
        auto fn = reinterpret_cast<int32_t(__fastcall*)(void*, const void*, void*, float, uint8_t, int8_t, int32_t)>(
            SymRelocated("?StartScriptFire@CFireManager@@QEAAHAEBVCVector@@PEAVCEntity@@MECH@Z"));
        if (!gm || !fn) return ErrJson("fire manager symbols not resolved");
        float pos[3] = {x, y, z};
        int h = fn((void*)gm, pos, nullptr, size, 1, 0, 0);
        return std::string("{\"ok\":true,\"handle\":") + std::to_string(h) + "}";
    }
    if (cmd == "fire_count") {
        float x = gf("x"), y = gf("y"), z = gf("z"), radius = gf("radius", 5.0f);
        uintptr_t gm = SymRelocated("?gFireManager@@3VCFireManager@@A");
        auto fn = reinterpret_cast<int32_t(__fastcall*)(void*, void*, float)>(
            SymRelocated("?GetNumFiresInRange@CFireManager@@QEAAHPEAVCVector@@M@Z"));
        if (!gm || !fn) return ErrJson("fire manager symbols not resolved");
        float pos[3] = {x, y, z};
        int n = fn((void*)gm, pos, radius);
        return std::string("{\"ok\":true,\"count\":") + std::to_string(n) + "}";
    }
    if (cmd == "tag_state") {
        uintptr_t desc = SymRelocated("?ms_tagDesc@CTagManager@@0PAUTagDesc@1@A");
        uintptr_t ntagsSym = SymRelocated("?ms_numTags@CTagManager@@0IA");
        uintptr_t ntaggedSym = SymRelocated("?ms_numTagged@CTagManager@@0IA");
        if (!desc || !ntagsSym || !ntaggedSym) return ErrJson("tag manager symbols not found");
        uint32_t ntags = ReadAt<uint32_t>(ntagsSym);
        uint32_t ntagged = ReadAt<uint32_t>(ntaggedSym);
        if (ntags > 150) ntags = 150;
        std::ostringstream o;
        o << "{\"ok\":true,\"num_tags\":" << ntags << ",\"num_tagged\":" << ntagged << ",\"tags\":[";
        for (uint32_t i = 0; i < ntags; ++i) {
            uintptr_t base = desc + (uintptr_t)i * 16;
            uintptr_t ent = ReadAt<uintptr_t>(base);
            uint8_t alpha = ReadAt<uint8_t>(base + 8);
            float x = 0, y = 0, z = 0;
            if (ent) GetEntityPos((void*)ent, x, y, z, nullptr);
            if (i) o << ",";
            o << "{\"i\":" << i << ",\"alpha\":" << (int)alpha << ",\"x\":" << JsonNum(x) << ",\"y\":" << JsonNum(y) << ",\"z\":" << JsonNum(z) << "}";
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "pickups_list") {
        uintptr_t sym = SymRelocated("?aPickUps@CPickups@@2PAVCPickup@@A");
        if (!sym) return ErrJson("aPickUps symbol not found");
        int wantType = args.count("type") ? gi("type", -1) : -1;
        int limit = gi("limit", 200);
        if (limit <= 0 || limit > 620) limit = 620;
        int stride = 40;
        std::ostringstream o;
        o << "{\"ok\":true,\"pickups\":[";
        bool first = true; int total = 0;
        for (int i = 0; i < 620; ++i) {
            uintptr_t base = sym + (uintptr_t)i * (uintptr_t)stride;
            int type = ReadAt<uint8_t>(base + 36);
            if (type == 0) continue;
            ++total;
            if (wantType >= 0 && type != wantType) continue;
            if (!first) o << ",";
            first = false;
            int16_t cx = ReadAt<int16_t>(base + 24), cy = ReadAt<int16_t>(base + 26), cz = ReadAt<int16_t>(base + 28);
            float value = ReadAt<float>(base + 0);
            int32_t monetary = ReadAt<int32_t>(base + 16);
            uint16_t moneyPerDay = ReadAt<uint16_t>(base + 30);
            uint16_t mi = ReadAt<uint16_t>(base + 32);
            uint16_t ref = ReadAt<uint16_t>(base + 34);
            uint8_t flags = ReadAt<uint8_t>(base + 37);
            uintptr_t obj = ReadAt<uintptr_t>(base + 8);
            o << "{\"i\":" << i << ",\"type\":" << type << ",\"x\":" << JsonNum(cx / 8.0f) << ",\"y\":" << JsonNum(cy / 8.0f)
              << ",\"z\":" << JsonNum(cz / 8.0f) << ",\"mi\":" << mi << ",\"ref\":" << ref << ",\"value\":" << JsonNum(value)
              << ",\"money\":" << monetary << ",\"money_per_day\":" << moneyPerDay << ",\"state\":" << (int)(flags & 1)
              << ",\"object\":" << (obj ? 1 : 0) << "}";
        }
        o << "],\"total\":" << total << "}";
        return o.str();
    }
    if (cmd == "water_cannon_state") {
        uintptr_t sym = SymRelocated("?aCannons@CWaterCannons@@2PAVCWaterCannon@@A");
        if (!sym) return ErrJson("water cannon symbol not found");
        std::ostringstream o;
        o << "{\"ok\":true,\"cannons\":[";
        for (int c = 0; c < 3; ++c) {
            uintptr_t base = sym + (uintptr_t)c * 0x3f8;
            uint32_t id = ReadAt<uint32_t>(base);
            int16_t closest = ReadAt<int16_t>(base + 4);
            uint32_t last = ReadAt<uint32_t>(base + 8);
            int used = 0;
            if (c) o << ",";
            o << "{\"id\":" << id << ",\"closest\":" << closest << ",\"last_ms\":" << last << ",\"points\":[";
            bool first = true;
            for (int i = 0; i < 32; ++i) {
                if (!ReadAt<uint8_t>(base + 780 + (uintptr_t)i)) continue;
                ++used;
                float x = ReadAt<float>(base + 12 + (uintptr_t)i * 12);
                float y = ReadAt<float>(base + 16 + (uintptr_t)i * 12);
                float z = ReadAt<float>(base + 20 + (uintptr_t)i * 12);
                float vx = ReadAt<float>(base + 396 + (uintptr_t)i * 12);
                float vy = ReadAt<float>(base + 400 + (uintptr_t)i * 12);
                float vz = ReadAt<float>(base + 404 + (uintptr_t)i * 12);
                if (!first) o << ",";
                first = false;
                o << "{\"i\":" << i << ",\"x\":" << JsonNum(x) << ",\"y\":" << JsonNum(y) << ",\"z\":" << JsonNum(z)
                  << ",\"vx\":" << JsonNum(vx) << ",\"vy\":" << JsonNum(vy) << ",\"vz\":" << JsonNum(vz) << "}";
            }
            o << "],\"used\":" << used << "}";
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "model_bounds") {
        int model = gi("model", -1);
        uintptr_t miPtrs = SymRelocated("?ms_modelInfoPtrs@CModelInfo@@0PAPEAVCBaseModelInfo@@A");
        uintptr_t mi = (miPtrs && model >= 0) ? ReadAt<uintptr_t>(miPtrs + (uintptr_t)model * sizeof(void*)) : 0;
        if (!mi) return ErrJson("model info not found");
        uintptr_t col = ReadAt<uintptr_t>(mi + (uintptr_t)FieldOffset("CBaseModelInfo", "m_pColModel", 24));
        if (!col) return ErrJson("no collision model");
        float mn[3] = { ReadAt<float>(col + 0), ReadAt<float>(col + 4), ReadAt<float>(col + 8) };
        float mx[3] = { ReadAt<float>(col + 12), ReadAt<float>(col + 16), ReadAt<float>(col + 20) };
        std::ostringstream o;
        o << "{\"ok\":true,\"model\":" << model << ",\"min\":[" << JsonNum(mn[0]) << "," << JsonNum(mn[1]) << "," << JsonNum(mn[2])
          << "],\"max\":[" << JsonNum(mx[0]) << "," << JsonNum(mx[1]) << "," << JsonNum(mx[2]) << "]}";
        return o.str();
    }
    if (cmd == "vehicle_extra") {
        int h = gi("handle", -1);
        uintptr_t poolSym = SymRelocated("?ms_pVehiclePool@CPools@@2PEAV?$CPool@VCVehicle@@$$BY0MEA@D@@EA");
        if (!poolSym) poolSym = SymRelocated("CPools::ms_pVehiclePool");
        uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
        if (!pool || h < 0) return ErrJson("vehicle pool unavailable");
        uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
        uintptr_t fmap = ReadAt<uintptr_t>(pool + 8);
        int32_t size = ReadAt<int32_t>(pool + 16);
        int slot = h >> 8, ref = h & 0xFF;
        if (!objects || !fmap || slot < 0 || slot >= size || ReadAt<uint8_t>(fmap + (uintptr_t)slot) != (uint8_t)ref)
            return ErrJson("vehicle handle not found");
        uintptr_t v = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CPlane", 3136);
        float height = 0.0f; bool haveHeight = false;
        int offH = FieldOffset("CAutomobile", "m_fHeightAboveRoad", 2700);
        if (offH >= 0) { height = ReadAt<float>(v + (uintptr_t)offH); haveHeight = true; }
        int offT = FieldOffset("CAutomobile", "m_fTyreTemp", 2712);
        float tyreTemp = offT >= 0 ? ReadAt<float>(v + (uintptr_t)offT) : 0.0f;
        uint32_t hflags = ReadAt<uint32_t>(v + (uintptr_t)FieldOffset("CVehicle", "hFlagsLocal", 1200));
        int nitroBoosts = (int)ReadAt<int8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_nNitroBoosts", 1510));
        int model = FieldInt((void*)v, "CEntity", "m_nModelIndex", 46) & 0xFFFF;
        std::ostringstream o;
        o << "{\"ok\":true,\"model\":" << model << ",\"height_above_road\":" << (haveHeight ? JsonNum(height) : "null")
          << ",\"tyre_temp\":" << JsonNum(tyreTemp) << ",\"nitro_boosts\":" << nitroBoosts
          << ",\"hflags\":" << hflags << ",\"nos_installed\":" << ((hflags & 524288u) ? "true" : "false") << "}";
        return o.str();
    }
    if (cmd == "prostitute_solicit") {
        int handle = gi("handle", -1);
        if (handle < 0) return ErrJson("prostitute_solicit needs handle");
        uintptr_t poolSym = SymRelocated("?ms_pPedPool@CPools@@2PEAV?$CPool@VCPed@@VCCopPed@@@@EA");
        if (!poolSym) poolSym = SymRelocated("CPools::ms_pPedPool");
        uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
        if (!pool) return ErrJson("ped pool not found");
        uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
        uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
        int slot = handle >> 8, ref = handle & 0xFF;
        if (!objects || !flags || ReadAt<uint8_t>(flags + (uintptr_t)slot) != (uint8_t)ref) return ErrJson("invalid ped handle");
        uintptr_t pro = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CCopPed", 2504);
        void* player = FindPlayerPedFn();
        if (!player) return ErrJson("no player");
        auto validFn = reinterpret_cast<bool(__fastcall*)(void*, void*)>(SymRelocated("?IsTaskValid@CTaskComplexProstituteSolicit@@SA_NPEAVCPed@@0@Z"));
        auto newFn = reinterpret_cast<void*(__fastcall*)(size_t)>(SymRelocated("??2@YAPEAX_K@Z"));
        auto ctorFn = reinterpret_cast<void(__fastcall*)(void*, void*)>(SymRelocated("??0CTaskComplexProstituteSolicit@@QEAA@PEAVCPed@@@Z"));
        auto addPrimary = reinterpret_cast<void(__fastcall*)(void*, void*, bool)>(SymRelocated("?AddTaskPrimaryMaybeInGroup@CPedIntelligence@@QEAAXPEAVCTask@@_N@Z"));
        if (!validFn || !newFn || !ctorFn || !addPrimary) return ErrJson("prostitute symbols not found");
        bool valid = validFn((void*)pro, player);
        if (!valid) return "{\"ok\":true,\"valid\":false}";
        if (gi("dry_run", 0)) return "{\"ok\":true,\"valid\":true,\"dry_run\":true}";
        uintptr_t tpSym = SymRelocated("?ms_pTaskPool@CPools@@2PEAV?$CPool@VCTask@@$$BY0KI@D@@EA");
        if (!tpSym) tpSym = SymRelocated("CPools::ms_pTaskPool");
        uintptr_t tp = tpSym ? ReadAt<uintptr_t>(tpSym) : 0;
        if (!tp) return ErrJson("task pool not found");
        uintptr_t tStorage = ReadAt<uintptr_t>(tp + 0);
        uintptr_t tFlags = ReadAt<uintptr_t>(tp + 8);
        int tSize = ReadAt<int>(tp + 16);
        int tFree = ReadAt<int>(tp + 20);
        if (!tStorage || !tFlags || tSize <= 0) return ErrJson("task pool invalid");
        int chosen = -1;
        for (int tries = 0; tries < tSize; tries++) {
            int idx = (tFree + 1 + tries) % tSize;
            if (idx < 0) idx += tSize;
            uint8_t fl = ReadAt<uint8_t>(tFlags + (uintptr_t)idx);
            if (fl & 0x80) { chosen = idx; break; }
        }
        if (chosen < 0) return ErrJson("task pool full");
        uint8_t oldFl = ReadAt<uint8_t>(tFlags + (uintptr_t)chosen);
        uint8_t newFl = (uint8_t)(((oldFl & 0x7F) + 1) & 0x7F);
        WriteAt<uint8_t>(tFlags + (uintptr_t)chosen, newFl);
        WriteAt<int>(tp + 20, chosen);
        void* mem = (void*)(tStorage + (uintptr_t)chosen * (uintptr_t)ClassSize("CTaskPool", 168));
        ctorFn(mem, player);
        int aiOff = FieldOffset("CPed", "m_pPedIntelligence", 1392);
        uintptr_t ai = ReadAt<uintptr_t>(pro + (uintptr_t)aiOff);
        if (!ai) return ErrJson("no pro ai");
        addPrimary((void*)ai, mem, false);
        std::ostringstream o; o << "{\"ok\":true,\"valid\":true,\"task\":\"0x" << std::hex << (unsigned long long)(uintptr_t)mem << std::dec << "\"}"; return o.str();
    }
    if (cmd == "task_info") {
        uintptr_t ped = 0;
        int handle = gi("handle", -1);
        if (handle >= 0) {
            uintptr_t poolSym = SymRelocated("?ms_pPedPool@CPools@@2PEAV?$CPool@VCPed@@VCCopPed@@@@EA");
            if (!poolSym) poolSym = SymRelocated("CPools::ms_pPedPool");
            uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
            if (!pool) return ErrJson("ped pool not found");
            uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
            uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
            int slot = handle >> 8, ref = handle & 0xFF;
            if (!objects || !flags || ReadAt<uint8_t>(flags + (uintptr_t)slot) != (uint8_t)ref) return ErrJson("invalid ped handle");
            ped = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CCopPed", 2504);
        } else {
            void* pp = FindPlayerPedFn();
            if (!pp) return ErrJson("no player");
            ped = (uintptr_t)pp;
        }
        int aiOff = FieldOffset("CPed", "m_pPedIntelligence", 1392);
        uintptr_t ai = ReadAt<uintptr_t>(ped + (uintptr_t)aiOff);
        if (!ai) return ErrJson("no ped intelligence");
        auto getTask = reinterpret_cast<void*(__fastcall*)(const void*)>(SymRelocated("?GetSimplestActiveTask@CTaskManager@@QEBAPEAVCTask@@XZ"));
        if (!getTask) return ErrJson("GetSimplestActiveTask symbol not found");
        uintptr_t tm = ai + 8;
        void* task = getTask((const void*)tm);
        uintptr_t vt = task ? ReadAt<uintptr_t>((uintptr_t)task) : 0;
        auto vtCheck = [&](const char* sym) -> bool {
            uintptr_t want = SymRelocated(sym);
            return want && vt == want;
        };
        bool isCarDrive = vtCheck("??_7CTaskSimpleCarDrive@@6B@");
        bool isSetDriver = vtCheck("??_7CTaskSimpleCarSetPedInAsDriver@@6B@");
        bool isWanderPro = vtCheck("??_7CTaskComplexWanderProstitute@@6B@");
        bool isSolicit = vtCheck("??_7CTaskComplexProstituteSolicit@@6B@");
        std::ostringstream o;
        o << "{\"ok\":true,\"ped\":\"0x" << std::hex << (unsigned long long)ped << "\",\"task\":\"0x" << (unsigned long long)(uintptr_t)task
          << "\",\"vtable\":\"0x" << vt << std::dec << "\",\"is_car_drive\":" << (isCarDrive ? "true" : "false")
          << ",\"is_set_driver\":" << (isSetDriver ? "true" : "false") << ",\"is_wander_prostitute\":" << (isWanderPro ? "true" : "false")
          << ",\"is_prostitute_solicit\":" << (isSolicit ? "true" : "false") << "}";
        return o.str();
    }
    if (cmd == "ped_wander") {
        int handle = gi("handle", -1);
        if (handle < 0) return ErrJson("ped_wander needs handle");
        uintptr_t poolSym = SymRelocated("?ms_pPedPool@CPools@@2PEAV?$CPool@VCPed@@VCCopPed@@@@EA");
        if (!poolSym) poolSym = SymRelocated("CPools::ms_pPedPool");
        uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
        if (!pool) return ErrJson("ped pool not found");
        uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
        uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
        int slot = handle >> 8, ref = handle & 0xFF;
        if (!objects || !flags || ReadAt<uint8_t>(flags + (uintptr_t)slot) != (uint8_t)ref) return ErrJson("invalid ped handle");
        uintptr_t ped = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CCopPed", 2504);
        auto getWander = reinterpret_cast<void*(__fastcall*)(const void*)>(SymRelocated("?GetWanderTaskByPedType@CTaskComplexWander@@SAPEAV1@AEBVCPed@@@Z"));
        auto addPrimary = reinterpret_cast<void(__fastcall*)(void*, void*, bool)>(SymRelocated("?AddTaskPrimaryMaybeInGroup@CPedIntelligence@@QEAAXPEAVCTask@@_N@Z"));
        if (!getWander || !addPrimary) return ErrJson("wander symbols not found");
        void* task = getWander((const void*)ped);
        int aiOff = FieldOffset("CPed", "m_pPedIntelligence", 1392);
        uintptr_t ai = ReadAt<uintptr_t>(ped + (uintptr_t)aiOff);
        if (!task || !ai) return ErrJson("wander task/ai null");
        addPrimary((void*)ai, task, false);
        { std::ostringstream o; o << "{\"ok\":true,\"handle\":" << handle << ",\"task\":\"0x" << std::hex << (unsigned long long)(uintptr_t)task << std::dec << "\"}"; return o.str(); }
    }
    if (cmd == "stunt_counter") {
        uintptr_t players = SymRelocated("?Players@CWorld@@2PAVCPlayerInfo@@A");
        uintptr_t focusAddr = SymRelocated("?PlayerInFocus@CWorld@@2EA");
        if (!players) return ErrJson("Players symbol not found");
        int focus = focusAddr ? (int)ReadAt<uint8_t>(focusAddr) : 0;
        int stride = ClassSize("CPlayerInfo", 0x190);
        if (stride < 0x150) stride = 0x190;
        uintptr_t info = players + (uintptr_t)focus * (uintptr_t)stride;
        std::string kind = arg("kind", "rear");
        uint32_t val = (uint32_t)gi("value", 6000);
        float dist = gf("dist", 50.0f);
        std::string cfield, dfield;
        if (kind == "rear") { cfield = "nBikeRearWheelCounter"; dfield = "fBikeRearWheelDist"; }
        else if (kind == "front") { cfield = "nBikeFrontWheelCounter"; dfield = "fBikeFrontWheelDist"; }
        else if (kind == "car2") { cfield = "nCarTwoWheelCounter"; dfield = "fCarTwoWheelDist"; }
        else return ErrJson("bad stunt_counter kind");
        int coff = FieldOffset("CPlayerInfo", cfield.c_str(), -1);
        int doff = FieldOffset("CPlayerInfo", dfield.c_str(), -1);
        if (coff < 0 || doff < 0) return ErrJson("stunt counter field offset not found");
        WriteAt<uint32_t>(info + (uintptr_t)coff, val);
        WriteAt<float>(info + (uintptr_t)doff, dist);
        std::ostringstream o;
        o << "{\"ok\":true,\"kind\":\"" << kind << "\",\"counter\":" << val << ",\"dist\":" << JsonNum(dist)
          << ",\"info\":\"0x" << [&]{ char b[32]; snprintf(b,sizeof(b),"0x%llX",(unsigned long long)info); return std::string(b); }() << "\"}";
        return o.str();
    }
    if (cmd == "melee_state") {
        void* p = FindPlayerPedFn();
        if (!p) return ErrJson("player ped not found");
        int combo = (int)ReadAt<int8_t>((uintptr_t)p + (uintptr_t)FieldOffset("CPed", "m_nExtraMeleeCombo", 2285));
        int flags = (int)ReadAt<uint8_t>((uintptr_t)p + (uintptr_t)FieldOffset("CPed", "m_nExtraMeleeComboFlags", 2286));
        return std::string("{\"ok\":true,\"combo\":") + std::to_string(combo) + ",\"flags\":" + std::to_string(flags) + "}";
    }
    if (cmd == "onscreen_counters") {
        uintptr_t base = SymRelocated("?OnscnTimer@CUserDisplay@@2VCOnscreenTimer@@A");
        if (!base) base = SymRelocated("CUserDisplay::OnscnTimer");
        if (!base) return ErrJson("OnscnTimer symbol not found");
        int cStride = ClassSize("COnscreenCounterEntry", 68);
        int cOff = FieldOffset("COnscreenTimer", "CounterEntry", 64);
        int tStride = ClassSize("COnscreenTimerEntry", 64);
        int tOff = FieldOffset("COnscreenTimer", "TimerEntry", 0);
        auto readStr = [](uintptr_t addr, int maxLen) {
            std::string out;
            for (int i = 0; i < maxLen; ++i) {
                char c = ReadAt<char>(addr + (uintptr_t)i);
                if (!c) break;
                out.push_back(c);
            }
            return out;
        };
        std::ostringstream o;
        o << "{\"ok\":true,\"counters\":[";
        for (int i = 0; i < 4; ++i) {
            uintptr_t e = base + (uintptr_t)cOff + (uintptr_t)i * (uintptr_t)cStride;
            if (i) o << ",";
            o << "{\"slot\":" << i
              << ",\"index\":" << ReadAt<uint32_t>(e + 0)
              << ",\"index2\":" << ReadAt<uint32_t>(e + 4)
              << ",\"key\":" << JsonStr(readStr(e + 8, 10))
              << ",\"method\":" << ReadAt<uint16_t>(e + 18)
              << ",\"string\":" << JsonStr(readStr(e + 20, 42))
              << ",\"counter\":" << (int)ReadAt<uint8_t>(e + 62)
              << ",\"flash\":" << (int)ReadAt<uint8_t>(e + 63)
              << ",\"colour\":" << (int)ReadAt<uint8_t>(e + 64) << "}";
        }
        o << "],\"timers\":[";
        for (int i = 0; i < 1; ++i) {
            uintptr_t e = base + (uintptr_t)tOff + (uintptr_t)i * (uintptr_t)tStride;
            if (i) o << ",";
            o << "{\"slot\":" << i << ",\"index\":" << ReadAt<uint32_t>(e + 0)
              << ",\"key\":" << JsonStr(readStr(e + 4, 10))
              << ",\"string\":" << JsonStr(readStr(e + 14, 42))
              << ",\"clock\":" << (int)ReadAt<uint8_t>(e + 56)
              << ",\"countdown\":" << (int)ReadAt<uint8_t>(e + 57) << "}";
        }
        o << "],\"display\":" << ((int)ReadAt<uint8_t>(base + (uintptr_t)FieldOffset("COnscreenTimer", "ClockOrCountersToDisplay", 336)) ? "true" : "false")
          << ",\"freeze\":" << ((int)ReadAt<uint8_t>(base + (uintptr_t)FieldOffset("COnscreenTimer", "FreezeTimers", 337)) ? "true" : "false") << "}";
        return o.str();
    }
    if (cmd == "hud_text") {
        auto readStr = [](uintptr_t addr, int maxLen) {
            std::string out;
            if (!addr) return out;
            for (int i = 0; i < maxLen; ++i) {
                char c = ReadAt<char>(addr + (uintptr_t)i);
                if (!c) break;
                out.push_back(c);
            }
            return out;
        };
        uintptr_t msg = SymRelocated("?m_Message@CHud@@2PADA");
        uintptr_t big = SymRelocated("?m_BigMessage@CHud@@2PAY0IA@DA");
        uintptr_t help = SymRelocated("?m_HelpMessage@CHud@@2PADA");
        uintptr_t hstate = SymRelocated("?m_HelpMessageState@CHud@@2HA");
        std::ostringstream o;
        o << "{\"ok\":true,\"message\":" << JsonStr(readStr(msg, 200))
          << ",\"help\":" << JsonStr(readStr(help, 200))
          << ",\"help_state\":" << (hstate ? ReadAt<int32_t>(hstate) : -999) << ",\"big\":[";
        if (big) {
            for (int r = 0; r < 7; ++r) {
                if (r) o << ",";
                o << JsonStr(readStr(big + (uintptr_t)r * 128, 128));
            }
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "hud_help") {
        uintptr_t msg = SymRelocated("?m_HelpMessage@CHud@@2PADA");
        uintptr_t state = SymRelocated("?m_HelpMessageState@CHud@@2HA");
        uintptr_t timer = SymRelocated("?m_HelpMessageTimer@CHud@@2HA");
        std::string text;
        if (msg) {
            for (int i = 0; i < 200; ++i) {
                char c = ReadAt<char>(msg + (uintptr_t)i);
                if (!c) break;
                text.push_back(c);
            }
        }
        std::ostringstream o;
        o << "{\"ok\":true,\"state\":" << (state ? ReadAt<int32_t>(state) : -999)
          << ",\"timer\":" << (timer ? ReadAt<int32_t>(timer) : -999)
          << ",\"message\":" << JsonStr(text) << "}";
        return o.str();
    }
    if (cmd == "player_breath") {
        uintptr_t players = SymRelocated("?Players@CWorld@@2PAVCPlayerInfo@@A");
        if (!players) return ErrJson("Players symbol not found");
        int stride = ClassSize("CPlayerInfo", 464);
        int offP = FieldOffset("CPlayerInfo", "PlayerPedData", 8);
        int offB = FieldOffset("CPlayerPedData", "m_fBreath", 88);
        int offE = FieldOffset("CPlayerPedData", "m_fSprintEnergy", 24);
        uintptr_t base = players + (uintptr_t)offP;
        uintptr_t a = base + (uintptr_t)offB;
        if (args.count("set")) WriteAt<float>(a, gf("set"));
        float v = ReadAt<float>(a);
        float energy = ReadAt<float>(base + (uintptr_t)offE);
        std::ostringstream o;
        o << "{\"ok\":true,\"breath\":" << JsonNum(v) << ",\"sprint_energy\":" << JsonNum(energy)
          << ",\"set\":" << (args.count("set") ? "true" : "false")
          << ",\"max\":" << JsonNum(1000.0f) << "}";
        return o.str();
    }
    if (cmd == "clock_get") {
        auto rdu8 = [](const char* sym) -> int { uintptr_t a = SymRelocated(sym); return a ? (int)ReadAt<uint8_t>(a) : -999; };
        std::ostringstream o;
        o << "{\"ok\":true,\"months\":" << rdu8("?ms_nGameClockMonths@CClock@@2EA")
          << ",\"days\":" << rdu8("?ms_nGameClockDays@CClock@@2EA")
          << ",\"hours\":" << rdu8("?ms_nGameClockHours@CClock@@2EA")
          << ",\"minutes\":" << rdu8("?ms_nGameClockMinutes@CClock@@2EA")
          << ",\"seconds\":" << (int)ReadAt<uint16_t>((uintptr_t)SymRelocated("?ms_nGameClockSeconds@CClock@@2GA")) << "}";
        return o.str();
    }
    if (cmd == "brain_list") return BrainListJson();
    if (cmd == "start_brain") {
        uintptr_t sfb = SymRelocated("CTheScripts::ScriptsForBrains");
        if (!sfb) sfb = SymRelocated("?ScriptsForBrains@CTheScripts@@2VCScriptsForBrains@@A");
        if (!sfb) return ErrJson("ScriptsForBrains symbol not found");
        int stride = ClassSize("script_brain_struct", 20);
        int offIdx = FieldOffset("script_brain_struct", "StreamedScriptIndex", 0);
        int offType = FieldOffset("script_brain_struct", "TypeOfBrain", 2);
        int offName = FieldOffset("script_brain_struct", "ScriptName", 12);
        uintptr_t sb = SymRelocated("CTheScripts::StreamedScripts");
        if (!sb) sb = SymRelocated("?StreamedScripts@CTheScripts@@2VCStreamedScripts@@A");
        int ssStride = ClassSize("streamed_script_struct", 40);
        int offSsName = FieldOffset("streamed_script_struct", "Filename", 12);
        int index = gi("index", -1);
        std::string want = arg("name");
        if (!want.empty()) {
            std::string low = want;
            for (auto& c : low) c = (char)tolower((unsigned char)c);
            if (low.size() > 4 && low.substr(low.size() - 4) == ".scm") low = low.substr(0, low.size() - 4);
            index = -1;
            for (int i = 0; i < 70; ++i) {
                uintptr_t e = sfb + (uintptr_t)i * (uintptr_t)stride;
                int idx = (int)ReadAt<int16_t>(e + (uintptr_t)offIdx);
                if (idx < 0) continue;
                char bname[16] = {};
                for (int k = 0; k < 8; ++k) bname[k] = ReadAt<char>(e + (uintptr_t)offName + (uintptr_t)k);
                char sname[32] = {};
                if (sb && idx < 80) {
                    uintptr_t se = sb + (uintptr_t)idx * (uintptr_t)ssStride;
                    for (int k = 0; k < 20; ++k) sname[k] = ReadAt<char>(se + (uintptr_t)offSsName + (uintptr_t)k);
                }
                std::string bn = bname, sn = sname;
                for (auto& c : bn) c = (char)tolower((unsigned char)c);
                for (auto& c : sn) c = (char)tolower((unsigned char)c);
                if (bn == low || sn == low) { index = i; break; }
            }
        }
        if (index < 0 || index >= 70) return ErrJson("script brain not found");
        uintptr_t e = sfb + (uintptr_t)index * (uintptr_t)stride;
        int idx = (int)ReadAt<int16_t>(e + (uintptr_t)offIdx);
        int type = (int)(int8_t)ReadAt<int8_t>(e + (uintptr_t)offType);
        if (idx < 0) return ErrJson("script brain has no streamed script");
        auto startFn = reinterpret_cast<void(__fastcall*)(void*, uint8_t, void*, uint8_t)>(
            SymRelocated("?StartNewStreamedScriptBrain@CScriptsForBrains@@QEAAXEPEAVCEntity@@E@Z"));
        if (!startFn) return ErrJson("StartNewStreamedScriptBrain symbol not found");
        if (type == 1 || type == 4) {
            int model = gi("model", -1);
            if (model < 0) return ErrJson("object brain needs model=<object model id>");
            if (!LoadModelNow(model)) return ErrJson("object brain model not loaded");
            {
                uintptr_t miPtrs = SymRelocated("?ms_modelInfoPtrs@CModelInfo@@0PAPEAVCBaseModelInfo@@A");
                uintptr_t mi = (miPtrs && model >= 0) ? ReadAt<uintptr_t>(miPtrs + (uintptr_t)model * sizeof(void*)) : 0;
                int colOff = FieldOffset("CBaseModelInfo", "m_pColModel", 24);
                if (!mi || !ReadAt<uintptr_t>(mi + (uintptr_t)colOff))
                    return ErrJson("object brain model has no collision model");
            }
            float x = gf("x"), y = gf("y"), z = gf("z");
            if (!args.count("x") || !args.count("y") || !args.count("z")) {
                void* pp = FindPlayerPedFn();
                if (!pp) return ErrJson("player ped not found");
                GetEntityPos(pp, x, y, z, nullptr);
                x += 2.0f;
            }
            ScriptBuf sb;
            uint16_t out = sb.OutLocal();
            sb.Op(0x0107).I(model).F(x).F(y).F(z).Out(out);
            ScriptResult r = RunScriptBytes(sb.code, false);
            if (!r.ok) return ErrJson(r.error);
            int objHandle = r.locals[out];
            uintptr_t objPtr = 0;
            {
                uintptr_t poolSym = SymRelocated("?ms_pObjectPool@CPools@@2PEAV?$CPool@VCObject@@VCCutsceneObject@@@@EA");
                if (!poolSym) poolSym = SymRelocated("CPools::ms_pObjectPool");
                uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
                if (pool && objHandle >= 0) {
                    uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
                    uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
                    int32_t size = ReadAt<int32_t>(pool + 16);
                    int slot = objHandle >> 8, ref = objHandle & 0xFF;
                    if (objects && flags && slot >= 0 && slot < size && ReadAt<uint8_t>(flags + (uintptr_t)slot) == (uint8_t)ref) {
                        objPtr = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CCutsceneObject", 536);
                        int offFlags = FieldOffset("CEntity", "m_nFlags", 40);
                        uint32_t nf = ReadAt<uint32_t>(objPtr + (uintptr_t)offFlags);
                        nf &= ~(1u << 24);
                        WriteAt<uint32_t>(objPtr + (uintptr_t)offFlags, nf);
                    }
                }
            }
            if (!objPtr) return ErrJson("object allocation failed");
            // Object script brains (e.g. vending_machine/arcade) test their activation range through
            // CObject::StreamedScriptBrainToLoad; set it to our brain index before starting.
            WriteAt<int16_t>(objPtr + (uintptr_t)FieldOffset("CObject", "StreamedScriptBrainToLoad", 464), (int16_t)index);
            bool startScriptNow = gi("start_script", 1) != 0;
            if (startScriptNow) startFn((void*)sfb, (uint8_t)index, (void*)objPtr, 0);
            return std::string("{\"ok\":true,\"brain_started\":") + (startScriptNow ? "true" : "false") + ",\"brain_index\":" + std::to_string(index) + ",\"streamed_index\":" +
                   std::to_string(idx) + ",\"type\":" + std::to_string(type) + ",\"object_handle\":" +
                   std::to_string(objHandle) + ",\"model\":" + std::to_string(model) + "}";
        }
        int pedModel = gi("model", -1);
        if (pedModel >= 0) {
            if (!LoadModelNow(pedModel)) return ErrJson("ped brain model not loaded");
            void* pp = FindPlayerPedFn();
            if (!pp) return ErrJson("player ped not found");
            float x = 0, y = 0, z = 0;
            GetEntityPos(pp, x, y, z, nullptr);
            if (args.count("x") && args.count("y") && args.count("z")) { x = gf("x"); y = gf("y"); z = gf("z"); }
            ScriptBuf sb;
            uint16_t out = sb.OutLocal();
            sb.Op(0x009A).I(4).I(pedModel).F(x + 2.0f).F(y).F(z - 1.0f).Out(out);
            ScriptResult r = RunScriptBytes(sb.code, false);
            if (!r.ok) return ErrJson(r.error);
            int pedHandle = r.locals[out];
            uintptr_t pedPtr = 0;
            {
                uintptr_t poolSym = SymRelocated("?ms_pPedPool@CPools@@2PEAV?$CPool@VCPed@@VCCopPed@@@@EA");
                if (!poolSym) poolSym = SymRelocated("CPools::ms_pPedPool");
                uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
                if (pool && pedHandle >= 0) {
                    uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
                    uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
                    int32_t size = ReadAt<int32_t>(pool + 16);
                    int slot = pedHandle >> 8, ref = pedHandle & 0xFF;
                    if (objects && flags && slot >= 0 && slot < size && ReadAt<uint8_t>(flags + (uintptr_t)slot) == (uint8_t)ref) {
                        pedPtr = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CCopPed", 2504);
                    }
                }
            }
            if (!pedPtr) return ErrJson("ped allocation failed");
            startFn((void*)sfb, (uint8_t)index, (void*)pedPtr, (uint8_t)(gi("attractor", 0) ? 1 : 0));
            return std::string("{\"ok\":true,\"brain_index\":") + std::to_string(index) + ",\"streamed_index\":" +
                   std::to_string(idx) + ",\"type\":" + std::to_string(type) + ",\"ped_handle\":" +
                   std::to_string(pedHandle) + ",\"model\":" + std::to_string(pedModel) + "}";
        }
        void* ped = FindPlayerPedFn();
        if (!ped) return ErrJson("player ped not found");
        startFn((void*)sfb, (uint8_t)index, ped, (uint8_t)(gi("attractor", 0) ? 1 : 0));
        return std::string("{\"ok\":true,\"brain_index\":") + std::to_string(index) + ",\"streamed_index\":" +
               std::to_string(idx) + ",\"type\":" + std::to_string(type) + "}";
    }
    if (cmd == "ped_bone_pos") {
        int pedHandle = gi("handle", -1), bone = gi("bone", 5);
        uintptr_t poolSym = SymRelocated("?ms_pPedPool@CPools@@2PEAV?$CPool@VCPed@@VCCopPed@@@@EA");
        if (!poolSym) poolSym = SymRelocated("CPools::ms_pPedPool");
        uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
        if (!pool || pedHandle < 0) return ErrJson("ped pool unavailable");
        uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
        uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
        int32_t size = ReadAt<int32_t>(pool + 16);
        int slot = pedHandle >> 8, ref = pedHandle & 0xFF;
        if (!objects || !flags || slot < 0 || slot >= size || ReadAt<uint8_t>(flags + (uintptr_t)slot) != (uint8_t)ref)
            return ErrJson("ped handle not found");
        uintptr_t ped = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CCopPed", 2504);
        auto getBone = reinterpret_cast<void(__fastcall*)(void*, void*, uint32_t, uint8_t)>(
            SymRelocated("?GetBonePosition@CPed@@QEAAXAEAURwV3d@@I_N@Z"));
        if (!getBone) return ErrJson("GetBonePosition symbol not found");
        float v[3] = {0.0f, 0.0f, 0.0f};
        getBone((void*)ped, v, (uint32_t)bone, 1);
        std::ostringstream o;
        o << "{\"ok\":true,\"bone\":" << bone << ",\"x\":" << JsonNum(v[0]) << ",\"y\":" << JsonNum(v[1]) << ",\"z\":" << JsonNum(v[2]) << "}";
        return o.str();
    }
    if (cmd == "nearby_peds") {
        void* local = FindPlayerPedFn();
        float cx = gf("x"), cy = gf("y"), cz = gf("z");
        return NearbyPoolJson(
            "?ms_pPedPool@CPools@@2PEAV?$CPool@VCPed@@VCCopPed@@@@EA", "CPools::ms_pPedPool",
            "CCopPed", 2504, "CPed", "m_nHealth", 1700, cx, cy, cz, gf("radius", 50.0f), gi("limit", 64), gi("model", -1),
            [&](uintptr_t e) { return local && (uintptr_t)local == e; });
    }
    if (cmd == "nearby_vehicles") {
        float cx = gf("x"), cy = gf("y"), cz = gf("z");
        return NearbyPoolJson(
            "?ms_pVehiclePool@CPools@@2PEAV?$CPool@VCVehicle@@$$BY0MEA@D@@EA", "CPools::ms_pVehiclePool",
            "CPlane", 3136, "CVehicle", "m_nHealth", 1572, cx, cy, cz, gf("radius", 50.0f), gi("limit", 64), gi("model", -1),
            [](uintptr_t) { return false; });
    }
    if (cmd == "new_game") {
        uintptr_t mm = SymRelocated("?FrontEndMenuManager@@3VCMenuManager@@A");
        if (!mm) mm = SymRelocated("FrontEndMenuManager");
        uintptr_t pack = SymRelocated("?bMissionPackGame@CGame@@2EA");
        auto doSettings = reinterpret_cast<void(__fastcall*)(void*)>(SymRelocated("?DoSettingsBeforeStartingAGame@CMenuManager@@QEAAXXZ"));
        if (!mm || !doSettings) return ErrJson("new_game symbols not resolved");
        if (pack) WriteAt<uint8_t>(pack, 0);
        int offWantsLoad = FieldOffset("CMenuManager", "WantsToLoad", 92);
        int offClose = FieldOffset("CMenuManager", "m_bWantsToCloseMenu", 46);
        WriteAt<uint8_t>(mm + (uintptr_t)offWantsLoad, 0);
        doSettings((void*)mm);
        WriteAt<uint8_t>(mm + (uintptr_t)offClose, 1);
        return "{\"ok\":true,\"starting_new_game\":true}";
    }
    if (cmd == "load_model") {
        int model = gi("model", -1);
        bool ok = LoadModelNow(model);
        return std::string("{\"ok\":") + (ok ? "true" : "false") + ",\"model\":" + std::to_string(model) + ",\"status\":" + std::to_string(ModelStatus(model)) + "}";
    }
    if (cmd == "skip_prologue") {
        int cleared = 0;
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        auto process0To99 = reinterpret_cast<int8_t(__fastcall*)(void*, int)>(
            SymRelocated("?ProcessCommands0To99@CRunningScript@@QEAACH@Z"));
        int offName = FieldOffset("CRunningScript", "ScriptName", 16);
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        int offOnly = FieldOffset("CRunningScript", "ThisMustBeTheOnlyMissionRunning", 268);
        for (int guard = 0; sc && guard < 512; ++guard) {
            const char* label = reinterpret_cast<const char*>(reinterpret_cast<uintptr_t>(sc) + (uintptr_t)offName);
            if (label && _strnicmp(label, "intro", 5) == 0) {
                if (process0To99) process0To99(sc, 0x004E);
                else WriteAt<uint8_t>(reinterpret_cast<uintptr_t>(sc) + (uintptr_t)offOnly, 0);
                ++cleared;
            }
            void* next = ReadAt<void*>(reinterpret_cast<uintptr_t>(sc) + (uintptr_t)offNext);
            if (!next || next == sc) break;
            sc = next;
        }
        uintptr_t onMission = SymRelocated("?OnAMissionFlag@CTheScripts@@2IA");
        if (onMission) WriteAt<int32_t>(onMission, 0);
        auto runNoArg = [&](uint16_t op) {
            ScriptBuf sb;
            sb.Op(op);
            RunScriptBytes(sb.code, false);
        };
        runNoArg(0x02EA); // CLEAR_CUTSCENE
        runNoArg(0x02EB); // RESTORE_CAMERA_JUMPCUT
        {
            ScriptBuf sb; sb.Op(0x04BB).I(0); RunScriptBytes(sb.code, false); // SET_AREA_VISIBLE 0
        }
        if (void* p = FindPlayerPedFn()) {
            int ph = GetPedRefFn(p);
            {
                ScriptBuf sb; sb.Op(0x0860).I(ph).I(0); RunScriptBytes(sb.code, false); // SET_CHAR_AREA_VISIBLE
            }
            int offArea = FieldOffset("CEntity", "m_areaCode", 67);
            WriteAt<uint8_t>(reinterpret_cast<uintptr_t>(p) + (uintptr_t)offArea, 0);
            {
                ScriptBuf sb; sb.Op(0x01B4).I(0).I(1); RunScriptBytes(sb.code, false); // SET_PLAYER_CONTROL on
            }
        }
        uintptr_t currAreaPtr = SymRelocated("?currArea@CGame@@2HA");
        if (currAreaPtr) WriteAt<int32_t>(currAreaPtr, 0);
        static auto getPad = reinterpret_cast<void* (__fastcall*)(int)>(SymRelocated("?GetPad@CPad@@SAPEAV1@H@Z"));
        if (getPad) {
            if (void* pad = getPad(0)) {
                int offDisable = FieldOffset("CPad", "DisablePlayerControls", 270);
                WriteAt<uint16_t>(reinterpret_cast<uintptr_t>(pad) + (uintptr_t)offDisable, 0);
            }
        }
        uintptr_t camPtr = SymRelocated("?TheCamera@@3VCCamera@@A");
        static auto fade = reinterpret_cast<void(__fastcall*)(void*, float, int16_t)>(SymRelocated("?Fade@CCamera@@QEAAXMF@Z"));
        if (camPtr && fade) fade(reinterpret_cast<void*>(camPtr), 0.0f, 1);
        return std::string("{\"ok\":true,\"cleared\":") + std::to_string(cleared) + "}";
    }
    if (cmd == "clothes_state") {
        uintptr_t players = SymRelocated("?Players@CWorld@@2PAVCPlayerInfo@@A");
        if (!players) players = SymRelocated("CWorld::Players");
        if (!players) return ErrJson("player infos symbol not found");
        int offData = FieldOffset("CPlayerInfo", "PlayerPedData", 8);
        int offClothes = FieldOffset("CPlayerPedData", "m_pClothes", 8);
        uintptr_t cl = ReadAt<uintptr_t>(players + (uintptr_t)offData + (uintptr_t)offClothes);
        if (!cl) return ErrJson("player clothes description not found");
        int modelsOff = FieldOffset("CPedClothesDesc", "modelsKeyArray", 0);
        int texOff = FieldOffset("CPedClothesDesc", "texturesKeyArray", 40);
        std::ostringstream o;
        o << "{\"ok\":true,\"models\":[";
        for (int i = 0; i < 10; ++i) { if (i) o << ","; o << ReadAt<uint32_t>(cl + (uintptr_t)modelsOff + (uintptr_t)i * 4); }
        o << "],\"textures\":[";
        for (int i = 0; i < 18; ++i) { if (i) o << ","; o << ReadAt<uint32_t>(cl + (uintptr_t)texOff + (uintptr_t)i * 4); }
        o << "],\"fat\":" << JsonNum(ReadAt<float>(cl + (uintptr_t)FieldOffset("CPedClothesDesc", "m_fatStat", 112)))
          << ",\"strength\":" << JsonNum(ReadAt<float>(cl + (uintptr_t)FieldOffset("CPedClothesDesc", "m_strengthStat", 116))) << "}";
        return o.str();
    }
    if (cmd == "clothes") {
        std::string tex = arg("texture"), mod = arg("model");
        int type = gi("type", 0);
        uintptr_t players = SymRelocated("?Players@CWorld@@2PAVCPlayerInfo@@A");
        if (!players) players = SymRelocated("CWorld::Players");
        if (!players || tex.empty() || mod.empty()) return ErrJson("clothes requires texture= model= type= and player symbol");
        int offData = FieldOffset("CPlayerInfo", "PlayerPedData", 8);
        int offClothes = FieldOffset("CPlayerPedData", "m_pClothes", 8);
        uintptr_t cl = ReadAt<uintptr_t>(players + (uintptr_t)offData + (uintptr_t)offClothes);
        if (!cl) return ErrJson("player clothes description not found");
        static auto setFn = reinterpret_cast<void(__fastcall*)(void*, const char*, const char*, int32_t)>(
            SymRelocated("?SetTextureAndModel@CPedClothesDesc@@QEAAXPEBD0H@Z"));
        static auto rebuildFn = reinterpret_cast<void(__fastcall*)(void*, bool)>(
            SymRelocated("?RebuildPlayer@CClothes@@SAXPEAVCPlayerPed@@_N@Z"));
        static auto hashFn = reinterpret_cast<uint32_t(__fastcall*)(const char*)>(
            SymRelocated("?GetUppercaseKey@CKeyGen@@SAIPEBD@Z"));
        if (!setFn || !rebuildFn || !hashFn) return ErrJson("clothes symbols not found");
        setFn((void*)cl, tex.c_str(), mod.c_str(), type);
        void* ped = FindPlayerPedFn();
        if (ped) rebuildFn(ped, false);
        uint32_t th = hashFn(tex.c_str()), mh = hashFn(mod.c_str());
        int modelsOff = FieldOffset("CPedClothesDesc", "modelsKeyArray", 0);
        int texOff = FieldOffset("CPedClothesDesc", "texturesKeyArray", 40);
        int modelSlot = -1;
        for (int i = 0; i < 10; ++i)
            if (ReadAt<uint32_t>(cl + (uintptr_t)modelsOff + (uintptr_t)i * 4) == mh) modelSlot = i;
        bool texFound = false, modelFound = modelSlot >= 0;
        for (int i = 0; i < 18; ++i)
            if (ReadAt<uint32_t>(cl + (uintptr_t)texOff + (uintptr_t)i * 4) == th) texFound = true;
        std::ostringstream o;
        o << "{\"ok\":true,\"texture\":\"" << JsonEscape(tex) << "\",\"model\":\"" << JsonEscape(mod)
          << "\",\"type\":" << type << ",\"texture_hash\":" << th << ",\"model_hash\":" << mh
          << ",\"model_slot\":" << modelSlot << ",\"texture_stored\":" << (texFound ? "true" : "false")
          << ",\"model_stored\":" << (modelFound ? "true" : "false") << "}";
        return o.str();
    }
    if (cmd == "load_anim_block") {
        std::string block = arg("block");
        if (block.empty()) return ErrJson("load_anim_block needs block=");
        static auto getIdx = reinterpret_cast<int(__fastcall*)(const char*)>(
            SymRelocated("?GetAnimationBlockIndex@CAnimManager@@SAHPEBD@Z"));
        uintptr_t blocksBase = SymRelocated("CAnimManager::ms_aAnimBlocks");
        if (!getIdx || !blocksBase) return ErrJson("animation block symbols not found");
        int idx = getIdx(block.c_str());
        if (idx < 0) return std::string("{\"ok\":false,\"error\":\"animation block not registered\",\"block\":\"") + JsonEscape(block) + "\"}";
        int stride = ClassSize("CAnimBlock", 32);
        int loadedOff = FieldOffset("CAnimBlock", "m_loaded", 16);
        uintptr_t b = blocksBase + (uintptr_t)idx * (uintptr_t)stride;
        bool loaded = ReadAt<uint8_t>(b + (uintptr_t)loadedOff) != 0;
        if (!loaded) {
            static auto req = reinterpret_cast<void(__fastcall*)(int, int)>(SymRelocated("?RequestModel@CStreaming@@SAXHH@Z"));
            static auto load = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?LoadAllRequestedModels@CStreaming@@SAX_N@Z"));
            if (req && load) {
                for (int attempt = 0; attempt < 4; ++attempt) {
                    req(25575 + idx, 4);
                    load(false);
                    if (ReadAt<uint8_t>(b + (uintptr_t)loadedOff)) { loaded = true; break; }
                }
            }
        }
        return std::string("{\"ok\":") + (loaded ? "true" : "false") + ",\"block\":\"" + JsonEscape(block) +
               "\",\"index\":" + std::to_string(idx) + ",\"loaded\":" + (loaded ? "true" : "false") + "}";
    }
    if (cmd == "load_ifp_file") {
        std::string path = arg("path");
        std::string block = arg("block");
        if (path.empty()) return ErrJson("load_ifp_file needs path=");
        auto open = reinterpret_cast<void* (__fastcall*)(int, int, const char*)>(SymRelocated("RwStreamOpen"));
        auto close = reinterpret_cast<uint8_t (__fastcall*)(void*, void*)>(SymRelocated("RwStreamClose"));
        auto loadAnim = reinterpret_cast<void (__fastcall*)(void*, uint8_t, const void*)>(
            SymRelocated("?LoadAnimFile@CAnimManager@@SAXPEAURwStream@@_NPEAY0CA@$$CBD@Z"));
        auto getIdx = reinterpret_cast<int (__fastcall*)(const char*)>(
            SymRelocated("?GetAnimationBlockIndex@CAnimManager@@SAHPEBD@Z"));
        if (!open || !close || !loadAnim || !getIdx) return ErrJson("animation loader symbols not found");
        void* stream = open(2 /*rwSTREAMFILENAME*/, 1 /*rwSTREAMREAD*/, path.c_str());
        if (!stream) return ErrJson("RwStreamOpen failed: " + path);
        loadAnim(stream, 1, nullptr);
        close(stream, nullptr);
        int idx = block.empty() ? -1 : getIdx(block.c_str());
        if (idx < 0 && !block.empty()) return ErrJson("loaded IFP but block not registered: " + block);
        int numAnims = 0;
        bool loaded = false;
        if (idx >= 0) {
            uintptr_t blocksBase = SymRelocated("CAnimManager::ms_aAnimBlocks");
            if (blocksBase) {
                int stride = ClassSize("CAnimBlock", 32);
                uintptr_t b = blocksBase + (uintptr_t)idx * (uintptr_t)stride;
                loaded = ReadAt<uint8_t>(b + (uintptr_t)FieldOffset("CAnimBlock", "m_loaded", 16)) != 0;
                numAnims = ReadAt<int32_t>(b + (uintptr_t)FieldOffset("CAnimBlock", "m_numAnims", 24));
            }
        }
        int numBlocks = 0;
        uintptr_t numBlocksPtr = SymRelocated("CAnimManager::ms_numAnimBlocks");
        if (!numBlocksPtr) numBlocksPtr = SymRelocated("?ms_numAnimBlocks@CAnimManager@@1HA");
        if (numBlocksPtr) numBlocks = ReadAt<int32_t>(numBlocksPtr);
        return std::string("{\"ok\":") + (loaded ? "true" : "false") + ",\"block\":\"" + JsonEscape(block) +
               "\",\"index\":" + std::to_string(idx) + ",\"loaded\":" + (loaded ? "true" : "false") +
               ",\"num_anims\":" + std::to_string(numAnims) + ",\"num_blocks\":" + std::to_string(numBlocks) + "}";
    }
    if (cmd == "unload_last_anim_file") {
        auto removeLast = reinterpret_cast<void (__fastcall*)()>(
            SymRelocated("?RemoveLastAnimFile@CAnimManager@@SAXXZ"));
        if (!removeLast) return ErrJson("RemoveLastAnimFile symbol not found");
        removeLast();
        int numBlocks = 0;
        uintptr_t numBlocksPtr = SymRelocated("CAnimManager::ms_numAnimBlocks");
        if (!numBlocksPtr) numBlocksPtr = SymRelocated("?ms_numAnimBlocks@CAnimManager@@1HA");
        if (numBlocksPtr) numBlocks = ReadAt<int32_t>(numBlocksPtr);
        return std::string("{\"ok\":true,\"num_blocks\":") + std::to_string(numBlocks) + "}";
    }
    if (cmd == "play_anim") {
        int handle = gi("handle", -1);
        std::string anim = arg("anim"), block = args.count("block") ? arg("block") : "ped";
        if (!handle || anim.empty() || block.empty()) return ErrJson("play_anim requires handle= anim= block=");
        ScriptBuf sb;
        sb.Op(0x0605).I(handle).S(anim.c_str()).S(block.c_str()).
            F(gf("delta", 4.0f)).I(gi("loop", 1)).I(0).I(0).I(0).I(gi("time", 0));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "cheat") {
        int slot = gi("slot", -1);
        if (slot < 0 || slot >= 92) return ErrJson("cheat slot out of range");
        uintptr_t table = SymRelocated("?m_aCheatFunctions@CCheat@@1PAP6AXXZA");
        if (!table) return ErrJson("cheat function table not found");
        uintptr_t fn = ReadAt<uintptr_t>(table + (uintptr_t)slot * sizeof(void*));
        if (!fn) return std::string("{\"ok\":true,\"slot\":") + std::to_string(slot) + ",\"has_function\":false}";
        auto effect = reinterpret_cast<void(__fastcall*)()>(fn);
        effect();
        uintptr_t active = SymRelocated("?m_aCheatsActive@CCheat@@1PAEA");
        bool isActive = active ? ReadAt<uint8_t>(active + (uintptr_t)slot) != 0 : false;
        uintptr_t cheated = SymRelocated("?m_bHasPlayerCheated@CCheat@@1_NA");
        bool hasCheated = cheated ? ReadAt<uint8_t>(cheated) != 0 : false;
        return std::string("{\"ok\":true,\"slot\":") + std::to_string(slot) + ",\"has_function\":true,\"active\":" +
               (isActive ? "true" : "false") + ",\"has_cheated\":" + (hasCheated ? "true" : "false") + "}";
    }
    if (cmd == "active_scripts") {
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        int offName = FieldOffset("CRunningScript", "ScriptName", 16);
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offPC = FieldOffset("CRunningScript", "PCPointer", 32);
        int offIS = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        int offSS = FieldOffset("CRunningScript", "bIsThisAStreamedScript", 247);
        std::ostringstream o;
        o << "{\"ok\":true,\"scripts\":[";
        int guard = 0;
        for (; sc && guard < 512; ++guard) {
            if (guard) o << ",";
            char name[16] = {};
            for (int k = 0; k < 8; ++k) name[k] = ReadAt<char>((uintptr_t)sc + (uintptr_t)offName + (uintptr_t)k);
            uintptr_t sb = ReadAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offBase);
            uintptr_t pc = ReadAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offPC);
            o << "{\"ptr\":\"" << [&]{ char b[32]; snprintf(b, sizeof(b), "0x%llX", (unsigned long long)(uintptr_t)sc); return std::string(b); }()
              << "\",\"name\":\"" << JsonEscape(name) << "\",\"mission\":" << (int)ReadAt<uint8_t>((uintptr_t)sc + offIS)
              << ",\"streamed\":" << (int)ReadAt<uint8_t>((uintptr_t)sc + offSS)
              << ",\"base\":\"0x" << std::hex << (unsigned long long)sb << std::dec
              << "\",\"pc\":\"0x" << std::hex << (unsigned long long)pc << std::dec << "\"}";
            void* next = ReadAt<void*>((uintptr_t)sc + (uintptr_t)offNext);
            if (!next || next == sc) break;
            sc = next;
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "streamed_info") {
        uintptr_t base = SymRelocated("CTheScripts::StreamedScripts");
        if (!base) base = SymRelocated("?StreamedScripts@CTheScripts@@2VCStreamedScripts@@A");
        if (!base) return ErrJson("StreamedScripts symbol not found");
        int stride = ClassSize("streamed_script_struct", 40);
        int nOff = FieldOffset("CStreamedScripts", "NumberOfStreamedScripts", 3284);
        int offMem = FieldOffset("streamed_script_struct", "pStreamedScriptMemory", 0);
        int offName = FieldOffset("streamed_script_struct", "Filename", 12);
        int offSize = FieldOffset("streamed_script_struct", "SizeInBytes", 32);
        int n = (int)ReadAt<uint16_t>(base + (uintptr_t)nOff);
        if (n < 0 || n > 82) n = 82;
        std::string want = arg("name","");
        int idx = gi("index", -1);
        if (idx < 0 && !want.empty()) {
            std::string low = want; for (auto& c : low) c = (char)tolower((unsigned char)c);
            for (int i = 0; i < n; ++i) {
                uintptr_t e = base + (uintptr_t)i * (uintptr_t)stride;
                char name[24] = {};
                for (int k = 0; k < 20; ++k) name[k] = ReadAt<char>(e + (uintptr_t)offName + (uintptr_t)k);
                std::string nm = name; for (auto& c : nm) c = (char)tolower((unsigned char)c);
                if (nm == low) { idx = i; break; }
            }
        }
        if (idx < 0 || idx >= n) return ErrJson("streamed script not found");
        uintptr_t e = base + (uintptr_t)idx * (uintptr_t)stride;
        char name[24] = {};
        for (int k = 0; k < 20; ++k) name[k] = ReadAt<char>(e + (uintptr_t)offName + (uintptr_t)k);
        uintptr_t mem = ReadAt<uintptr_t>(e + (uintptr_t)offMem);
        int sz = ReadAt<int32_t>(e + (uintptr_t)offSize);
        std::ostringstream hx;
        for (int k = 0; mem && k < 24; ++k) { char b[4]; snprintf(b,sizeof(b),"%02x", (unsigned)ReadAt<uint8_t>(mem+(uintptr_t)k)); hx << b; }
        std::ostringstream o;
        o << "{\"ok\":true,\"index\":" << idx << ",\"name\":\"" << JsonEscape(name) << "\",\"mem\":\"0x" << std::hex << (unsigned long long)mem
          << "\",\"size\":" << std::dec << sz << ",\"head\":\"" << hx.str() << "\"}";
        return o.str();
    }
    if (cmd == "script_ptr_info") {
        std::string ps = arg("ptr", "");
        if (ps.empty()) return ErrJson("script_ptr_info needs ptr");
        uintptr_t target = (uintptr_t)strtoull(ps.c_str(), nullptr, 0);
        if (!target) return ErrJson("bad ptr");
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        int offName = FieldOffset("CRunningScript", "ScriptName", 16);
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offPC = FieldOffset("CRunningScript", "PCPointer", 32);
        int offIS = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        int offSS = FieldOffset("CRunningScript", "bIsThisAStreamedScript", 247);
        int index = -1, found = -1;
        for (int guard = 0; sc && guard < 512; ++guard, ++index) {
            if ((uintptr_t)sc == target) { found = guard; break; }
            void* next = ReadAt<void*>((uintptr_t)sc + (uintptr_t)offNext);
            if (!next || next == sc) break;
            sc = next;
        }
        char name[16] = {};
        for (int k = 0; k < 8; ++k) name[k] = ReadAt<char>(target + (uintptr_t)offName + (uintptr_t)k);
        uintptr_t base = ReadAt<uintptr_t>(target + (uintptr_t)offBase);
        uintptr_t pc = ReadAt<uintptr_t>(target + (uintptr_t)offPC);
        std::ostringstream o;
        int offActive = FieldOffset("CRunningScript", "bActive", 244);
        int offActTime = FieldOffset("CRunningScript", "ActivateTime", 252);
        int offBrain = FieldOffset("CRunningScript", "ScriptBrainType", 249);
        o << "{\"ok\":true,\"in_active\":" << (found >= 0 ? "true" : "false") << ",\"active_index\":" << found
          << ",\"name\":\"" << JsonEscape(name) << "\",\"mission\":" << (int)ReadAt<uint8_t>(target + offIS)
          << ",\"streamed\":" << (int)ReadAt<uint8_t>(target + offSS)
          << ",\"bActive\":" << (int)ReadAt<uint8_t>(target + (uintptr_t)offActive)
          << ",\"activate_time\":" << (long long)ReadAt<uint32_t>(target + (uintptr_t)offActTime)
          << ",\"brain_type\":" << (int)ReadAt<int8_t>(target + (uintptr_t)offBrain)
          << ",\"base\":\"0x" << std::hex << (unsigned long long)base << "\""
          << ",\"pc\":\"0x" << (unsigned long long)pc << std::dec << "\""
          << ",\"rel\":" << (base && pc >= base ? (long long)(pc - base) : -1) << "}";
        return o.str();
    }
    if (cmd == "script_goto_ptr") {
        std::string ps = arg("ptr", "");
        if (ps.empty()) return ErrJson("script_goto_ptr needs ptr");
        uintptr_t target = (uintptr_t)strtoull(ps.c_str(), nullptr, 0);
        if (!target) return ErrJson("bad ptr");
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offPC = FieldOffset("CRunningScript", "PCPointer", 32);
        int offAndOr = FieldOffset("CRunningScript", "AndOrState", 256);
        int offCmp = FieldOffset("CRunningScript", "CmpFlag", 245);
        uintptr_t base = ReadAt<uintptr_t>(target + (uintptr_t)offBase);
        if (!base) return ErrJson("script has no base");
        int rel = gi("rel", 0);
        uintptr_t pc = base + (uintptr_t)(intptr_t)rel;
        WriteAt<uintptr_t>(target + (uintptr_t)offPC, pc);
        if (offAndOr >= 0) WriteAt<int16_t>(target + (uintptr_t)offAndOr, 0);
        if (offCmp >= 0) WriteAt<uint8_t>(target + (uintptr_t)offCmp, 0);
        std::ostringstream o;
        o << "{\"ok\":true,\"ptr\":\"0x" << std::hex << (unsigned long long)target << "\",\"rel\":" << std::dec << rel
          << ",\"base\":\"0x" << std::hex << (unsigned long long)base << "\",\"pc\":\"0x" << (unsigned long long)pc << "\"}";
        return o.str();
    }
    if (cmd == "script_call_ptr") {
        std::string ps = arg("ptr", "");
        if (ps.empty()) return ErrJson("script_call_ptr needs ptr");
        uintptr_t target = (uintptr_t)strtoull(ps.c_str(), nullptr, 0);
        if (!target) return ErrJson("bad ptr");
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offPC = FieldOffset("CRunningScript", "PCPointer", 32);
        int offStack = FieldOffset("CRunningScript", "PCStack", 40);
        int offDepth = FieldOffset("CRunningScript", "StackDepth", 104);
        uintptr_t base = ReadAt<uintptr_t>(target + (uintptr_t)offBase);
        if (!base) return ErrJson("script has no base");
        int rel = gi("rel", 0), retRel = gi("return_rel", 0);
        int depth = (int)ReadAt<uint16_t>(target + (uintptr_t)offDepth);
        if (depth < 0 || depth >= 8) return ErrJson("script stack full");
        WriteAt<uintptr_t>(target + (uintptr_t)offStack + (uintptr_t)depth * sizeof(uintptr_t), base + (uintptr_t)(intptr_t)retRel);
        WriteAt<uint16_t>(target + (uintptr_t)offDepth, (uint16_t)(depth + 1));
        WriteAt<uintptr_t>(target + (uintptr_t)offPC, base + (uintptr_t)(intptr_t)rel);
        std::ostringstream o;
        o << "{\"ok\":true,\"ptr\":\"0x" << std::hex << (unsigned long long)target << "\",\"rel\":" << std::dec << rel
          << ",\"return_rel\":" << retRel << ",\"depth\":" << (depth+1) << "}";
        return o.str();
    }
    if (cmd == "script_goto") {
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offPC = FieldOffset("CRunningScript", "PCPointer", 32);
        int offIS = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        int offName = FieldOffset("CRunningScript", "ScriptName", 16);
        int offAndOr = FieldOffset("CRunningScript", "AndOrState", 256);
        int offCmp = FieldOffset("CRunningScript", "CmpFlag", 245);
        std::string want = arg("name", "");
        void* target = nullptr;
        for (int guard = 0; sc && guard < 512; ++guard) {
            bool match = false;
            if (want.empty()) match = ReadAt<uint8_t>((uintptr_t)sc + (uintptr_t)offIS) != 0;
            else {
                char nm[16] = {};
                for (int k = 0; k < 15; ++k) nm[k] = ReadAt<char>((uintptr_t)sc + (uintptr_t)offName + (uintptr_t)k);
                match = _stricmp(nm, want.c_str()) == 0;
            }
            if (match) { target = sc; break; }
            void* next = ReadAt<void*>((uintptr_t)sc + (uintptr_t)offNext);
            if (!next || next == sc) break;
            sc = next;
        }
        if (!target) return ErrJson(want.empty() ? "no active mission script" : "script not active");
        uintptr_t base = ReadAt<uintptr_t>((uintptr_t)target + (uintptr_t)offBase);
        if (!base) {
            // main.scm runs directly from ScriptSpace with a null base and absolute offsets.
            base = SymRelocated("?ScriptSpace@CTheScripts@@2PAEA");
            if (!base) return ErrJson("ScriptSpace symbol not found");
        }
        int rel = gi("rel", 0);
        uintptr_t pc = base + (uintptr_t)(intptr_t)rel;
        WriteAt<uintptr_t>((uintptr_t)target + (uintptr_t)offPC, pc);
        if (offAndOr >= 0) WriteAt<int16_t>((uintptr_t)target + (uintptr_t)offAndOr, 0);
        if (offCmp >= 0) WriteAt<uint8_t>((uintptr_t)target + (uintptr_t)offCmp, 0);
        std::ostringstream o;
        o << "{\"ok\":true,\"rel\":" << rel << ",\"base\":\"0x" << std::hex << (unsigned long long)base
          << "\",\"pc\":\"0x" << (unsigned long long)pc << "\"}";
        return o.str();
    }
    if (cmd == "start_main_script") {
        uintptr_t space = SymRelocated("?ScriptSpace@CTheScripts@@2PAEA");
        if (!space) return ErrJson("ScriptSpace symbol not found");
        int rel = gi("rel", -1);
        if (rel < 0 || rel >= 200000) return ErrJson("start_main_script needs rel within main script (0..199999)");
        auto startFn = reinterpret_cast<void* (__fastcall*)(uint8_t*)>(SymRelocated("?StartNewScript@CTheScripts@@SAPEAVCRunningScript@@PEAE@Z"));
        if (!startFn) return ErrJson("StartNewScript symbol not found");
        void* sc = startFn((uint8_t*)(space + (uintptr_t)rel));
        if (!sc) return ErrJson("no idle script slot");
        std::ostringstream o;
        o << "{\"ok\":true,\"rel\":" << rel << ",\"script\":\"0x" << std::hex << (unsigned long long)(uintptr_t)sc << "\"}";
        return o.str();
    }
    if (cmd == "script_code") {
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        int offName = FieldOffset("CRunningScript", "ScriptName", 16);
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offPC = FieldOffset("CRunningScript", "PCPointer", 32);
        int offIS = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        std::string want = arg("name", "");
        void* target = nullptr;
        for (int guard = 0; sc && guard < 512; ++guard) {
            bool match = false;
            if (want.empty()) match = ReadAt<uint8_t>((uintptr_t)sc + (uintptr_t)offIS) == 0;
            else {
                char nm[16] = {};
                for (int k = 0; k < 15; ++k) nm[k] = ReadAt<char>((uintptr_t)sc + (uintptr_t)offName + (uintptr_t)k);
                match = _stricmp(nm, want.c_str()) == 0;
            }
            if (match) { target = sc; break; }
            void* next = ReadAt<void*>((uintptr_t)sc + (uintptr_t)offNext);
            if (!next || next == sc) break;
            sc = next;
        }
        if (!target) return ErrJson("script not active");
        uintptr_t pc = ReadAt<uintptr_t>((uintptr_t)target + (uintptr_t)offPC);
        uintptr_t base = ReadAt<uintptr_t>((uintptr_t)target + (uintptr_t)offBase);
        int off = gi("offset", -2048);
        int len = gi("len", 4096);
        if (len < 0 || len > 16384) len = 4096;
        uintptr_t start = pc + (uintptr_t)(intptr_t)off;
        std::ostringstream o;
        o << "{\"ok\":true,\"name\":" << JsonStr(want) << ",\"base\":\"0x" << std::hex << (unsigned long long)base
          << "\",\"pc\":\"0x" << (unsigned long long)pc << std::dec << "\",\"start\":\"0x" << std::hex << (unsigned long long)start
          << "\",\"len\":" << len << ",\"hex\":\"";
        static const char* hx = "0123456789abcdef";
        for (int i = 0; i < len; ++i) {
            uint8_t b = ReadAt<uint8_t>(start + (uintptr_t)i);
            o << hx[b >> 4] << hx[b & 15];
        }
        o << "\"}";
        return o.str();
    }
    if (cmd == "script_local") {
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        int offIS = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        int offName = FieldOffset("CRunningScript", "ScriptName", 16);
        int offOnly = FieldOffset("CRunningScript", "ThisMustBeTheOnlyMissionRunning", 268);
        int offLocals = FieldOffset("CRunningScript", "Locals", 108);
        std::string want = arg("name", "");
        void* target = nullptr;
        for (int guard = 0; sc && guard < 512; ++guard) {
            bool match = false;
            if (want.empty()) match = ReadAt<uint8_t>((uintptr_t)sc + (uintptr_t)offIS) != 0;
            else {
                char nm[16] = {};
                for (int k = 0; k < 15; ++k) nm[k] = ReadAt<char>((uintptr_t)sc + (uintptr_t)offName + (uintptr_t)k);
                match = _stricmp(nm, want.c_str()) == 0;
            }
            if (match) { target = sc; break; }
            void* next = ReadAt<void*>((uintptr_t)sc + (uintptr_t)offNext);
            if (!next || next == sc) break;
            sc = next;
        }
        if (!target) return ErrJson(want.empty() ? "no active mission script" : "script not active");
        int idx = gi("index", -1);
        if (idx < 0 || idx >= 1024) return ErrJson("local index out of range");
        uintptr_t addr = 0;
        if (ReadAt<uint8_t>((uintptr_t)target + (uintptr_t)offOnly) != 0) {
            uintptr_t arr = SymRelocated("?LocalVariablesForCurrentMission@CTheScripts@@2PAHA");
            if (!arr) arr = SymRelocated("?LocalVariablesForCurrentMission@CTheScripts@@2PAHA");
            if (!arr) return ErrJson("LocalVariablesForCurrentMission symbol not found");
            addr = arr + (uintptr_t)idx * 4;
        } else {
            addr = (uintptr_t)target + (uintptr_t)offLocals + (uintptr_t)idx * 4;
        }
        if (args.count("value")) WriteAt<int32_t>(addr, gi("value", 0));
        if (args.count("fvalue")) WriteAt<float>(addr, gf("fvalue", 0.0f));
        std::ostringstream o;
        o << "{\"ok\":true,\"index\":" << idx << ",\"int\":" << ReadAt<int32_t>(addr)
          << ",\"float\":" << JsonNum(ReadAt<float>(addr)) << "}";
        return o.str();
    }
    if (cmd == "script_patch" || cmd == "script_hold") {
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offPC = FieldOffset("CRunningScript", "PCPointer", 32);
        int offIS = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        int offName = FieldOffset("CRunningScript", "ScriptName", 16);
        std::string want = arg("name", "");
        void* target = nullptr;
        for (int guard = 0; sc && guard < 512; ++guard) {
            bool match = false;
            if (want.empty()) match = ReadAt<uint8_t>((uintptr_t)sc + (uintptr_t)offIS) != 0;
            else {
                char nm[16] = {};
                for (int k = 0; k < 15; ++k) nm[k] = ReadAt<char>((uintptr_t)sc + (uintptr_t)offName + (uintptr_t)k);
                match = _stricmp(nm, want.c_str()) == 0;
            }
            if (match) { target = sc; break; }
            void* next = ReadAt<void*>((uintptr_t)sc + (uintptr_t)offNext);
            if (!next || next == sc) break;
            sc = next;
        }
        if (!target) return ErrJson(want.empty() ? "no active mission script" : "script not active");
        uintptr_t base = ReadAt<uintptr_t>((uintptr_t)target + (uintptr_t)offBase);
        if (!base) return ErrJson("mission base null");
        if (cmd == "script_hold") {
            // Keep BaseAddressOfThisScript unchanged; park the mission in an unused tail with an infinite wait loop.
            uintptr_t at = base + 68000;
            static const uint8_t loop[11] = {0x01, 0x00, 0x04, 0x00, 0x02, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00};
            int32_t back = -68000;
            memcpy((void*)(at + 7), &back, 4);
            for (size_t i = 0; i < sizeof(loop); ++i) WriteAt<uint8_t>(at + (uintptr_t)i, loop[i]);
            WriteAt<uintptr_t>((uintptr_t)target + (uintptr_t)offPC, at);
            return "{\"ok\":true,\"held\":true}";
        }
        int rel = gi("rel", 0);
        std::string hex = arg("hex", "");
        if (rel < 0 || hex.empty() || (hex.size() % 2) != 0) return ErrJson("bad rel/hex");
        uintptr_t dst = base + (uintptr_t)rel;
        for (size_t i = 0; i + 1 < hex.size(); i += 2) {
            auto hc = [](char c) -> int { return c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1; };
            int a = hc(hex[i]), b = hc(hex[i + 1]);
            if (a < 0 || b < 0) return ErrJson("bad hex");
            WriteAt<uint8_t>(dst + (size_t)(i / 2), (uint8_t)((a << 4) | b));
        }
        return std::string("{\"ok\":true,\"wrote\":") + std::to_string(hex.size() / 2) + "}";
    }
    if (cmd == "mission_menu") {
        int idx = gi("index", -1);
        uintptr_t arr = SymRelocated("?MultiScriptArray@CTheScripts@@2PAUmulti_script_struct@@A");
        uintptr_t numPtr = SymRelocated("?NumberOfMissionScripts@CTheScripts@@2FA");
        uintptr_t space = SymRelocated("?ScriptSpace@CTheScripts@@2PAEA");
        if (!arr || !numPtr || !space) return ErrJson("mission symbols not found");
        int count = (int)ReadAt<uint16_t>(numPtr);
        if (idx < 0 || idx >= count) return ErrJson("mission index out of range");
        int stride = ClassSize("multi_script_struct", 4);
        int32_t off = ReadAt<int32_t>(arr + (uintptr_t)idx * (uintptr_t)stride);
        if (off < 0) return ErrJson("invalid mission offset");
        const size_t kMain = 200000, kMission = 69000;
        uint8_t* dest = (uint8_t*)(space + kMain);
        memset(dest, 0, kMission);
        std::wstring mainScm = GameDataPath(L"data\\script\\main.scm");
        if (!ReadFileRangeInto(mainScm, (uint64_t)off, kMission, dest)) return ErrJson("failed to read main.scm mission bytes");
        std::string text = arg("text", "");
        if (!text.empty()) {
            uintptr_t txt = SymRelocated("?TheText@@3VCText@@A");
            auto loadText = reinterpret_cast<void(__fastcall*)(void*, char*)>(SymRelocated("?LoadMissionText@CText@@QEAAXPEAD@Z"));
            if (txt && loadText) {
                char buf[32] = {};
                strncpy(buf, text.c_str(), sizeof(buf) - 1);
                loadText((void*)txt, buf);
            }
        }
        int patchRel = gi("patch_rel", -1);
        if (patchRel >= 0 && patchRel + 11 <= (int)kMission) {
            // Infinite hold loop: WAIT 0; GOTO -patchRel (target = Base - (-patchRel) = Base + patchRel).
            uint8_t* at = dest + patchRel;
            at[0] = 0x01; at[1] = 0x00; at[2] = 0x04; at[3] = 0x00;
            at[4] = 0x02; at[5] = 0x00; at[6] = 0x01;
            int32_t back = -patchRel;
            memcpy(at + 7, &back, 4);
        }
        auto startFn = reinterpret_cast<void* (__fastcall*)(uint8_t*)>(SymRelocated("?StartNewScript@CTheScripts@@SAPEAVCRunningScript@@PEAE@Z"));
        if (!startFn) return ErrJson("StartNewScript symbol not found");
        void* sc = startFn(dest);
        if (!sc) return ErrJson("no idle script slot");
        int offIsMission = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        int offOnly = FieldOffset("CRunningScript", "ThisMustBeTheOnlyMissionRunning", 268);
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offPC = FieldOffset("CRunningScript", "PCPointer", 32);
        WriteAt<uint8_t>((uintptr_t)sc + (uintptr_t)offIsMission, 1);
        WriteAt<uint8_t>((uintptr_t)sc + (uintptr_t)offOnly, 1);
        WriteAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offBase, (uintptr_t)dest);
        int startRel = gi("start_rel", 0);
        WriteAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offPC, (uintptr_t)(dest + startRel));
        uintptr_t already = SymRelocated("?bAlreadyRunningAMissionScript@CTheScripts@@2EA");
        if (already) WriteAt<uint8_t>(already, 1);
        auto clearSkip = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?ClearSkip@CGameLogic@@SAX_N@Z"));
        if (clearSkip) clearSkip(false);
        std::ostringstream o;
        o << "{\"ok\":true,\"index\":" << idx << ",\"offset\":" << off << ",\"start_rel\":" << startRel
          << ",\"script\":\"0x" << std::hex << (unsigned long long)(uintptr_t)sc << "\"}";
        return o.str();
    }
    if (cmd == "mission_list") {
        uintptr_t arr = SymRelocated("?MultiScriptArray@CTheScripts@@2PAUmulti_script_struct@@A");
        uintptr_t numPtr = SymRelocated("?NumberOfMissionScripts@CTheScripts@@2FA");
        if (!arr || !numPtr) return ErrJson("mission table symbols not found");
        int count = (int)ReadAt<uint16_t>(numPtr);
        if (count < 0 || count > 200) count = 200;
        int stride = ClassSize("multi_script_struct", 4);
        std::ostringstream o;
        o << "{\"ok\":true,\"count\":" << count << ",\"missions\":[";
        for (int i = 0; i < count; ++i) {
            if (i) o << ",";
            int off = ReadAt<int32_t>(arr + (uintptr_t)i * (uintptr_t)stride);
            o << "{\"index\":" << i << ",\"offset\":" << off << "}";
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "launch_mission") {
        int idx = gi("index", -1);
        uintptr_t arr = SymRelocated("?MultiScriptArray@CTheScripts@@2PAUmulti_script_struct@@A");
        uintptr_t numPtr = SymRelocated("?NumberOfMissionScripts@CTheScripts@@2FA");
        uintptr_t space = SymRelocated("?ScriptSpace@CTheScripts@@2PAEA");
        if (!arr || !numPtr || !space) return ErrJson("mission symbols not found");
        int count = (int)ReadAt<uint16_t>(numPtr);
        if (idx < 0 || idx >= count) return ErrJson("mission index out of range");
        int stride = ClassSize("multi_script_struct", 4);
        int32_t off = ReadAt<int32_t>(arr + (uintptr_t)idx * (uintptr_t)stride);
        if (off < 0) return ErrJson("invalid mission offset");
        const size_t kMain = 200000, kMission = 69000;
        uint8_t* dest = (uint8_t*)(space + kMain);
        memset(dest, 0, kMission);
        std::wstring mainScm = GameDataPath(L"data\\script\\main.scm");
        if (!ReadFileRangeInto(mainScm, (uint64_t)off, kMission, dest)) return ErrJson("failed to read main.scm mission bytes");
        auto startFn = reinterpret_cast<void* (__fastcall*)(uint8_t*)>(SymRelocated("?StartNewScript@CTheScripts@@SAPEAVCRunningScript@@PEAE@Z"));
        if (!startFn) return ErrJson("StartNewScript symbol not found");
        void* sc = startFn(dest);
        if (!sc) return ErrJson("no idle script slot");
        int offIsMission = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        int offOnly = FieldOffset("CRunningScript", "ThisMustBeTheOnlyMissionRunning", 268);
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        WriteAt<uint8_t>((uintptr_t)sc + (uintptr_t)offIsMission, 1);
        WriteAt<uint8_t>((uintptr_t)sc + (uintptr_t)offOnly, 1);
        WriteAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offBase, (uintptr_t)dest);
        if (args.count("start_rel")) {
            int offPC2 = FieldOffset("CRunningScript", "PCPointer", 32);
            int startRel2 = gi("start_rel", 0);
            WriteAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offPC2, (uintptr_t)(dest + startRel2));
        }
        uintptr_t already = SymRelocated("?bAlreadyRunningAMissionScript@CTheScripts@@2EA");
        if (already) WriteAt<uint8_t>(already, 1);
        auto clearSkip = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?ClearSkip@CGameLogic@@SAX_N@Z"));
        if (clearSkip) clearSkip(false);
        if (args.count("local_index")) {
            int li = gi("local_index", -1);
            int lv = gi("local_value", 0);
            uintptr_t lvBase = SymRelocated("?LocalVariablesForCurrentMission@CTheScripts@@2PAHA");
            if (li >= 0 && li < 1024 && lvBase) {
                WriteAt<int32_t>(lvBase + (uintptr_t)li * 4, lv);
            }
        }
        std::ostringstream o;
        o << "{\"ok\":true,\"index\":" << idx << ",\"offset\":" << off << ",\"script\":\"0x"
          << std::hex << (unsigned long long)(uintptr_t)sc << std::dec << "\"}";
        return o.str();
    }
    if (cmd == "terminate_mission") {
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        auto proc = reinterpret_cast<int8_t(__fastcall*)(void*, int)>(
            SymRelocated("?ProcessCommands0To99@CRunningScript@@QEAACH@Z"));
        int offIsMission = FieldOffset("CRunningScript", "IsThisAMissionScript", 246);
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        int cleared = 0;
        for (int guard = 0; sc && guard < 512; ++guard) {
            void* next = ReadAt<void*>((uintptr_t)sc + (uintptr_t)offNext);
            bool isMission = ReadAt<uint8_t>((uintptr_t)sc + (uintptr_t)offIsMission) != 0;
            if (isMission && proc) {
                proc(sc, 0x004E);
                ++cleared;
            }
            if (!next || next == sc) break;
            sc = next;
        }
        uintptr_t already = SymRelocated("?bAlreadyRunningAMissionScript@CTheScripts@@2EA");
        if (already) WriteAt<uint8_t>(already, 0);
        uintptr_t onMission = SymRelocated("?OnAMissionFlag@CTheScripts@@2IA");
        if (onMission) WriteAt<int32_t>(onMission, 0);
        return std::string("{\"ok\":true,\"terminated\":") + std::to_string(cleared) + "}";
    }
    if (cmd == "streamed_list") {
        uintptr_t base = SymRelocated("CTheScripts::StreamedScripts");
        if (!base) base = SymRelocated("?StreamedScripts@CTheScripts@@2VCStreamedScripts@@A");
        if (!base) return ErrJson("StreamedScripts symbol not found");
        int stride = ClassSize("streamed_script_struct", 40);
        int nOff = FieldOffset("CStreamedScripts", "NumberOfStreamedScripts", 3284);
        int offMem = FieldOffset("streamed_script_struct", "pStreamedScriptMemory", 0);
        int offUsers = FieldOffset("streamed_script_struct", "NumberOfUsers", 8);
        int offFileIdx = FieldOffset("streamed_script_struct", "IndexUsedByScriptFile", 10);
        int offName = FieldOffset("streamed_script_struct", "Filename", 12);
        int offSize = FieldOffset("streamed_script_struct", "SizeInBytes", 32);
        int n = (int)ReadAt<uint16_t>(base + (uintptr_t)nOff);
        if (n < 0 || n > 82) n = 82;
        std::ostringstream o;
        o << "{\"ok\":true,\"count\":" << n << ",\"scripts\":[";
        for (int i = 0; i < n; ++i) {
            uintptr_t e = base + (uintptr_t)i * (uintptr_t)stride;
            uintptr_t mem = ReadAt<uintptr_t>(e + (uintptr_t)offMem);
            int users = (int)ReadAt<uint8_t>(e + (uintptr_t)offUsers);
            int fileIdx = (int)ReadAt<int16_t>(e + (uintptr_t)offFileIdx);
            char name[24] = {};
            for (int k = 0; k < 20; ++k) name[k] = ReadAt<char>(e + (uintptr_t)offName + (uintptr_t)k);
            int size = ReadAt<int32_t>(e + (uintptr_t)offSize);
            if (i) o << ",";
            o << "{\"index\":" << i << ",\"name\":\"" << JsonEscape(name) << "\",\"fileIndex\":" << fileIdx
              << ",\"size\":" << size << ",\"users\":" << users << ",\"loaded\":" << (mem ? "true" : "false") << "}";
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "load_streamed_script" || cmd == "start_streamed_script" || cmd == "stop_streamed_script") {
        uintptr_t base = SymRelocated("CTheScripts::StreamedScripts");
        if (!base) base = SymRelocated("?StreamedScripts@CTheScripts@@2VCStreamedScripts@@A");
        if (!base) return ErrJson("StreamedScripts symbol not found");
        int stride = ClassSize("streamed_script_struct", 40);
        int nOff = FieldOffset("CStreamedScripts", "NumberOfStreamedScripts", 3284);
        int offMem = FieldOffset("streamed_script_struct", "pStreamedScriptMemory", 0);
        int offUsers = FieldOffset("streamed_script_struct", "NumberOfUsers", 8);
        int offName = FieldOffset("streamed_script_struct", "Filename", 12);
        int n = (int)ReadAt<uint16_t>(base + (uintptr_t)nOff);
        if (n < 0 || n > 82) n = 82;
        int idx = gi("index", -1);
        std::string want = arg("name");
        if (!want.empty() && want.size() > 4) {
            std::string low = want;
            for (auto& c : low) c = (char)tolower((unsigned char)c);
            if (low.size() > 4 && low.substr(low.size() - 4) == ".scm") want = want.substr(0, want.size() - 4);
        }
        if (idx < 0 && !want.empty()) {
            for (int i = 0; i < n; ++i) {
                char name[24] = {};
                uintptr_t e = base + (uintptr_t)i * (uintptr_t)stride;
                for (int k = 0; k < 20; ++k) name[k] = ReadAt<char>(e + (uintptr_t)offName + (uintptr_t)k);
                if (_stricmp(name, want.c_str()) == 0) { idx = i; break; }
            }
        }
        if (idx < 0 || idx >= n) return ErrJson("streamed script not found");
        uintptr_t e = base + (uintptr_t)idx * (uintptr_t)stride;
        char name[24] = {};
        for (int k = 0; k < 20; ++k) name[k] = ReadAt<char>(e + (uintptr_t)offName + (uintptr_t)k);
        if (cmd == "load_streamed_script") {
            uintptr_t mem = ReadAt<uintptr_t>(e + (uintptr_t)offMem);
            if (!mem) {
                static auto req = reinterpret_cast<void(__fastcall*)(int, int)>(SymRelocated("?RequestModel@CStreaming@@SAXHH@Z"));
                static auto load = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?LoadAllRequestedModels@CStreaming@@SAX_N@Z"));
                if (!req || !load) return ErrJson("streaming symbols not found");
                for (int attempt = 0; attempt < 4 && !ReadAt<uintptr_t>(e + (uintptr_t)offMem); ++attempt) {
                    req(26230 + idx, 4);
                    load(false);
                }
                mem = ReadAt<uintptr_t>(e);
            }
            return std::string("{\"ok\":") + (mem ? "true" : "false") + ",\"index\":" + std::to_string(idx) +
                   ",\"name\":\"" + JsonEscape(name) + "\",\"loaded\":" + (mem ? "true" : "false") + "}";
        }
        if (cmd == "start_streamed_script") {
            uintptr_t mem = ReadAt<uintptr_t>(e + (uintptr_t)offMem);
            if (!mem) {
                static auto req = reinterpret_cast<void(__fastcall*)(int, int)>(SymRelocated("?RequestModel@CStreaming@@SAXHH@Z"));
                static auto load = reinterpret_cast<void(__fastcall*)(bool)>(SymRelocated("?LoadAllRequestedModels@CStreaming@@SAX_N@Z"));
                if (req && load) for (int attempt = 0; attempt < 4 && !ReadAt<uintptr_t>(e + (uintptr_t)offMem); ++attempt) { req(26230 + idx, 4); load(false); }
                mem = ReadAt<uintptr_t>(e);
            }
            if (!mem) return ErrJson("streamed script failed to load");
            auto startNs = reinterpret_cast<void* (__fastcall*)(uint8_t*)>(
                SymRelocated("?StartNewScript@CTheScripts@@SAPEAVCRunningScript@@PEAE@Z"));
            if (!startNs) return ErrJson("StartNewScript symbol not found");
            void* sc = startNs((uint8_t*)mem);
            if (!sc) return ErrJson("streamed script did not start");
            {
                int offBase2 = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
                int offSS2 = FieldOffset("CRunningScript", "bIsThisAStreamedScript", 247);
                WriteAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offBase2, mem);
                if (offSS2 >= 0) WriteAt<uint8_t>((uintptr_t)sc + (uintptr_t)offSS2, 1);
                uint8_t users = ReadAt<uint8_t>(e + (uintptr_t)offUsers);
                WriteAt<uint8_t>(e + (uintptr_t)offUsers, (uint8_t)(users + 1));
                auto dontNeed = reinterpret_cast<void(__fastcall*)(int)>(SymRelocated("?SetMissionDoesntRequireModel@CStreaming@@SAXH@Z"));
                if (dontNeed) dontNeed(26230 + idx);
                if (args.count("rel")) {
                    int offP3 = FieldOffset("CRunningScript", "PCPointer", 32);
                    int offAndOr3 = FieldOffset("CRunningScript", "AndOrState", 256);
                    int offCmp3 = FieldOffset("CRunningScript", "CmpFlag", 245);
                    int rel = gi("rel", 0);
                    WriteAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offP3, mem + (uintptr_t)(intptr_t)rel);
                    if (offAndOr3 >= 0) WriteAt<int16_t>((uintptr_t)sc + (uintptr_t)offAndOr3, 0);
                    if (offCmp3 >= 0) WriteAt<uint8_t>((uintptr_t)sc + (uintptr_t)offCmp3, 0);
                }
            }
            std::string locArg = arg("locals");
            int localsSet = 0;
            if (!locArg.empty()) {
                int offLocals = FieldOffset("CRunningScript", "Locals", 108);
                std::string item;
                std::istringstream ls(locArg);
                int li = 0;
                while (std::getline(ls, item, ',') && li < 34) {
                    if (item.empty()) { ++li; continue; }
                    uintptr_t addr = (uintptr_t)sc + (uintptr_t)offLocals + (uintptr_t)li * 4;
                    if (item.find('.') != std::string::npos || item.find('e') != std::string::npos || item.find('E') != std::string::npos) {
                        WriteAt<float>(addr, (float)atof(item.c_str()));
                    } else {
                        WriteAt<int32_t>(addr, (int32_t)strtol(item.c_str(), nullptr, 0));
                    }
                    ++localsSet; ++li;
                }
            }
            char snm[16] = {};
            {
                int offN2 = FieldOffset("CRunningScript", "ScriptName", 16);
                int offB2 = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
                int offP2 = FieldOffset("CRunningScript", "PCPointer", 32);
                for (int k = 0; k < 15; ++k) snm[k] = ReadAt<char>((uintptr_t)sc + (uintptr_t)offN2 + (uintptr_t)k);
                uintptr_t bb = ReadAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offB2);
                uintptr_t pp = ReadAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offP2);
                uintptr_t ap = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
                uintptr_t ah = ap ? ReadAt<uintptr_t>(ap) : 0;
                std::ostringstream o;
                o << "{\"ok\":true,\"index\":" << idx << ",\"name\":\"" << JsonEscape(name) << "\",\"script\":\"0x"
                  << std::hex << (unsigned long long)(uintptr_t)sc << "\",\"slot_name\":\"" << JsonEscape(snm)
                  << "\",\"slot_base\":\"0x" << (unsigned long long)bb << "\",\"slot_pc\":\"0x" << (unsigned long long)pp
                  << "\",\"active_head\":\"0x" << (unsigned long long)ah << std::dec << "\",\"locals_set\":" << localsSet << "}";
                return o.str();
            }
        }
        // stop_streamed_script
        uintptr_t mem = ReadAt<uintptr_t>(e + (uintptr_t)offMem);
        if (!mem) return "{\"ok\":true,\"terminated\":false,\"reason\":\"not loaded\"}";
        uintptr_t activePtr = SymRelocated("?pActiveScripts@CTheScripts@@2PEAVCRunningScript@@EA");
        void* sc = activePtr ? ReadAt<void*>(activePtr) : nullptr;
        auto proc = reinterpret_cast<int8_t(__fastcall*)(void*, int)>(
            SymRelocated("?ProcessCommands0To99@CRunningScript@@QEAACH@Z"));
        int offBase = FieldOffset("CRunningScript", "BaseAddressOfThisScript", 24);
        int offNext = FieldOffset("CRunningScript", "pNext", 0);
        bool terminated = false;
        for (int guard = 0; sc && guard < 512; ++guard) {
            void* next = ReadAt<void*>((uintptr_t)sc + (uintptr_t)offNext);
            uintptr_t sb = ReadAt<uintptr_t>((uintptr_t)sc + (uintptr_t)offBase);
            if (sb == mem && proc) {
                proc(sc, 0x004E);
                terminated = true;
                break;
            }
            if (!next || next == sc) break;
            sc = next;
        }
        return std::string("{\"ok\":true,\"index\":") + std::to_string(idx) + ",\"name\":\"" + JsonEscape(name) +
               "\",\"terminated\":" + (terminated ? "true" : "false") + "}";
    }
    if (cmd == "streaming_info") {
        int model = gi("model", -1);
        uintptr_t infoBase = SymRelocated("?ms_aInfoForModel@CStreaming@@2PAVCStreamingInfo@@A");
        int status = ModelStatus(model);
        int flags = -1, image = -1, cdSize = 0;
        if (infoBase && model >= 0) {
            uintptr_t e = infoBase + (uintptr_t)model * (uintptr_t)ClassSize("CStreamingInfo", 20);
            flags = ReadAt<uint8_t>(e + (uintptr_t)FieldOffset("CStreamingInfo", "m_flags", 6));
            image = ReadAt<uint8_t>(e + (uintptr_t)FieldOffset("CStreamingInfo", "m_image", 7));
            cdSize = ReadAt<int32_t>(e + (uintptr_t)FieldOffset("CStreamingInfo", "m_cdSize", 12));
        }
        uintptr_t memUsedPtr = SymRelocated("?ms_memoryUsed@CStreaming@@0HA");
        uintptr_t memAvailPtr = SymRelocated("?ms_memoryAvailable@CStreaming@@2IA");
        int memUsed = memUsedPtr ? ReadAt<int32_t>(memUsedPtr) : -1;
        int memAvail = memAvailPtr ? ReadAt<uint32_t>(memAvailPtr) : 0;
        int txdIdx = -1, animIdx = -1;
        uintptr_t miPtrs = SymRelocated("?ms_modelInfoPtrs@CModelInfo@@0PAPEAVCBaseModelInfo@@A");
        if (miPtrs && model >= 0) {
            uintptr_t mi = ReadAt<uintptr_t>(miPtrs + (uintptr_t)model * sizeof(void*));
            if (mi) {
                txdIdx = (int)ReadAt<int16_t>(mi + (uintptr_t)FieldOffset("CBaseModelInfo", "m_txdIndex", 14));
                animIdx = ReadAt<int32_t>(mi + (uintptr_t)FieldOffset("CClumpModelInfo", "m_animFileIndex", 48));
            }
        }
        auto infoFor = [&](int idx, int& st, int& fl, int& sz) {
            st = fl = -1; sz = 0;
            if (infoBase && idx >= 0) {
                uintptr_t e = infoBase + (uintptr_t)idx * (uintptr_t)ClassSize("CStreamingInfo", 20);
                st = (int)ReadAt<uint8_t>(e + (uintptr_t)FieldOffset("CStreamingInfo", "m_status", 16));
                fl = (int)ReadAt<uint8_t>(e + (uintptr_t)FieldOffset("CStreamingInfo", "m_flags", 6));
                sz = ReadAt<int32_t>(e + (uintptr_t)FieldOffset("CStreamingInfo", "m_cdSize", 12));
            }
        };
        int txdSt = -1, txdFl = -1, txdSz = 0, animSt = -1, animFl = -1, animSz = 0;
        int animNext = -999, animPrev = -999;
        if (txdIdx >= 0) infoFor(txdIdx + 20000, txdSt, txdFl, txdSz);
        if (animIdx >= 0) {
            infoFor(animIdx + 25575, animSt, animFl, animSz);
            if (infoBase) {
                uintptr_t ae = infoBase + (uintptr_t)(animIdx + 25575) * (uintptr_t)ClassSize("CStreamingInfo", 20);
                animNext = (int)ReadAt<int16_t>(ae + (uintptr_t)FieldOffset("CStreamingInfo", "m_nextIndex", 0));
                animPrev = (int)ReadAt<int16_t>(ae + (uintptr_t)FieldOffset("CStreamingInfo", "m_prevIndex", 2));
            }
        }
        uintptr_t nreqPtr = SymRelocated("?ms_numModelsRequested@CStreaming@@0HA");
        uintptr_t npriPtr = SymRelocated("?ms_numPriorityRequests@CStreaming@@0HA");
        uintptr_t sListPtr = SymRelocated("?ms_pStartRequestedList@CStreaming@@0PEAVCStreamingInfo@@EA");
        uintptr_t eListPtr = SymRelocated("?ms_pEndRequestedList@CStreaming@@0PEAVCStreamingInfo@@EA");
        int nreq = nreqPtr ? ReadAt<int32_t>(nreqPtr) : -1;
        int npri = npriPtr ? ReadAt<int32_t>(npriPtr) : -1;
        long long sList = sListPtr ? (long long)ReadAt<uintptr_t>(sListPtr) : 0;
        long long eList = eListPtr ? (long long)ReadAt<uintptr_t>(eListPtr) : 0;
        int big = 0;
        uintptr_t bigPtr = SymRelocated("?ms_bLoadingBigModel@CStreaming@@0_NA");
        if (bigPtr) big = (int)ReadAt<uint8_t>(bigPtr);
        uintptr_t cutProcPtr = SymRelocated("?ms_cutsceneProcessing@CCutsceneMgr@@0_NA");
        uintptr_t cutRunPtr = SymRelocated("?ms_running@CCutsceneMgr@@0_NA");
        uintptr_t procCutOnlyPtr = SymRelocated("?bProcessCutsceneOnly@CWorld@@2EA");
        int cutProc = cutProcPtr ? (int)ReadAt<uint8_t>(cutProcPtr) : -1;
        int cutRun = cutRunPtr ? (int)ReadAt<uint8_t>(cutRunPtr) : -1;
        int procCutOnly = procCutOnlyPtr ? (int)ReadAt<uint8_t>(procCutOnlyPtr) : -1;
        std::ostringstream o;
        o << "{\"ok\":true,\"model\":" << model << ",\"status\":" << status << ",\"flags\":" << flags
          << ",\"image\":" << image << ",\"cdSize\":" << cdSize << ",\"txdIndex\":" << txdIdx
          << ",\"txdStatus\":" << txdSt << ",\"txdFlags\":" << txdFl << ",\"txdCdSize\":" << txdSz
          << ",\"animIndex\":" << animIdx << ",\"animStatus\":" << animSt << ",\"animFlags\":" << animFl
          << ",\"animCdSize\":" << animSz << ",\"animNext\":" << animNext << ",\"animPrev\":" << animPrev
          << ",\"numReq\":" << nreq << ",\"numPri\":" << npri << ",\"bigModel\":" << big
          << ",\"startList\":" << sList << ",\"endList\":" << eList
          << ",\"cutsceneProcessing\":" << cutProc << ",\"cutsceneRunning\":" << cutRun << ",\"bProcessCutsceneOnly\":" << procCutOnly
          << ",\"memoryUsed\":" << memUsed << ",\"memoryAvailable\":" << memAvail << "}";
        return o.str();
    }
    if (cmd == "script") {
        std::string hex = arg("hex");
        if (hex.empty()) return ErrJson("script needs hex=<bytecode>");
        if (hex.size() % 2) return ErrJson("script hex must have an even length");
        std::vector<uint8_t> bytes;
        bytes.reserve(hex.size() / 2);
        for (size_t i = 0; i < hex.size(); i += 2) {
            uint64_t v = 0;
            if (!ParseHex(hex.substr(i, 2), v)) return ErrJson("invalid hex byte");
            bytes.push_back((uint8_t)v);
        }
        bool mission = gi("mission", 0) != 0;
        ScriptResult r = RunScriptBytes(bytes, mission);
        if (!r.ok) return ErrJson(r.error);
        std::ostringstream o;
        o << "{\"ok\":true,\"cond\":" << (r.cond ? "true" : "false") << ",\"locals\":[";
        for (int i = 0; i < 32; ++i) { if (i) o << ","; o << r.locals[i]; }
        o << "]}";
        return o.str();
    }
    void* p = FindPlayerPedFn();
    int ph = GetPedRefFn(p);
    if (cmd == "teleport") {
        if (!p || ph < 0) return ErrJson("no player");
        float x = gf("x"), y = gf("y"), z = gf("z");
        int area = gi("area", 0);
        ScriptBuf sb;
        sb.Op(0x00A1).I(ph).F(x).F(y).F(z - 1.0f);
        std::string resp = RunHighLevelScript(sb, {});
        if (resp.find("\"ok\":true") == 0) {
            int offArea = FieldOffset("CEntity", "m_areaCode", 67);
            WriteAt<uint8_t>((uintptr_t)p + (uintptr_t)offArea, (uint8_t)(area & 0xFF));
            uintptr_t ca = SymRelocated("?currArea@CGame@@2HA");
            if (ca) WriteAt<int32_t>(ca, area);
        }
        return resp;
    }
    if (cmd == "set_health") {
        if (!p || ph < 0) return ErrJson("no player");
        ScriptBuf sb;
        sb.Op(0x0223).I(ph).I(gi("value", 100));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "set_heading") {
        if (!p || ph < 0) return ErrJson("no player");
        ScriptBuf sb;
        sb.Op(0x0173).I(ph).F(gf("degrees"));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "give_weapon") {
        if (!p || ph < 0) return ErrJson("no player");
        int w = gi("weapon", -1), ammo = gi("ammo", 9999);
        void* info = GetWeaponInfoFn(w, 1);
        if (info) {
            int model = FieldInt(info, "CWeaponInfo", "m_modelId", 12);
            if (model > 0 && !LoadModelNow(model)) return ErrJson("weapon model not loaded");
        }
        ScriptBuf sb;
        sb.Op(0x01B2).I(ph).I(w).I(ammo);
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "select_weapon") {
        if (!p || ph < 0) return ErrJson("no player");
        int w = gi("weapon", -1);
        void* info = GetWeaponInfoFn(w, 1);
        if (info) {
            int model = FieldInt(info, "CWeaponInfo", "m_modelId", 12);
            if (model > 0 && !LoadModelNow(model)) return ErrJson("weapon model not loaded");
        }
        // Set the player's chosen weapon through the script command, then apply it directly
        // to the ped so the current weapon updates immediately even while in a vehicle.
        ScriptBuf sb;
        sb.Op(0x01B9).I(ph).I(w);
        RunHighLevelScript(sb, {});
        int slot = -1;
        int slotsOff = FieldOffset("CPed", "m_WeaponSlots", 1832);
        int wStride = ClassSize("CWeapon", 32);
        int wTypeOff = FieldOffset("CWeapon", "m_eWeaponType", 0);
        for (int i = 0; i < 13; ++i) {
            int t = ReadAt<int32_t>((uintptr_t)p + (uintptr_t)slotsOff + (uintptr_t)i * (uintptr_t)wStride + (uintptr_t)wTypeOff);
            if (t == w) { slot = i; break; }
        }
        if (slot < 0) return ErrJson("weapon not in ped slots");
        static auto setCur = reinterpret_cast<void(__fastcall*)(void*, int)>(SymRelocated("?SetCurrentWeapon@CPed@@QEAAXH@Z"));
        if (setCur) setCur(p, slot);
        WriteAt<uint8_t>((uintptr_t)p + (uintptr_t)FieldOffset("CPed", "m_nCurrentWeapon", 2260), (uint8_t)slot);
        return std::string("{\"ok\":true,\"weapon\":") + std::to_string(w) + ",\"slot\":" + std::to_string(slot) + "}";
    }
    if (cmd == "spawn_vehicle") {
        int model = gi("model", -1);
        float x = gf("x"), y = gf("y"), z = gf("z"), heading = gf("heading", 0.0f);
        if (!LoadModelNow(model)) return ErrJson("vehicle model not loaded");
        ScriptBuf sb;
        uint16_t out = sb.OutLocal();
        sb.Op(0x00A5).I(model).F(x).F(y).F(z).Out(out);
        ScriptResult r = RunScriptBytes(sb.code, false);
        if (!r.ok) return ErrJson(r.error);
        int h = r.locals[out];
        if (h >= 0 && args.count("heading")) {
            ScriptBuf sh;
            sh.Op(0x0175).I(h).F(heading);
            RunScriptBytes(sh.code, false);
        }
        return std::string("{\"ok\":true,\"handle\":") + std::to_string(h) + "}";
    }
    if (cmd == "delete_vehicle") {
        ScriptBuf sb;
        sb.Op(0x00A6).I(gi("handle", -1));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "warp_vehicle") {
        if (!p || ph < 0) return ErrJson("no player");
        ScriptBuf sb;
        sb.Op(0x036A).I(ph).I(gi("handle", -1));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "warp_passenger") {
        if (!p || ph < 0) return ErrJson("no player");
        ScriptBuf sb;
        sb.Op(0x0430).I(ph).I(gi("handle", -1)).I(gi("seat", 0));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "vehicle_info") {
        int handle = gi("handle", -1);
        uintptr_t v = VehicleFromHandle(handle);
        if (!v) return "{\"ok\":true,\"valid\":false}";
        float x, y, z;
        GetEntityPos((void*)v, x, y, z, nullptr);
        int model = FieldInt((void*)v, "CEntity", "m_nModelIndex", 46) & 0xFFFF;
        float health = FieldFloat((void*)v, "CVehicle", "m_nHealth", 1572);
        int c1 = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_colour1", 1388));
        int c2 = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_colour2", 1389));
        int c3 = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_colour3", 1390));
        int c4 = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_colour4", 1391));
        int comp1 = (int)ReadAt<int8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_comp1", 1392));
        int comp2 = (int)ReadAt<int8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_comp2", 1393));
        int upOff = FieldOffset("CVehicle", "m_upgrades", 1394);
        int nitro = (int)ReadAt<int8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_nNitroBoosts", 1510));
        std::ostringstream o;
        int doorLock = ReadAt<int32_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_eDoorLockState", 1644));
        int alarm = (int)ReadAt<uint16_t>(v + (uintptr_t)FieldOffset("CVehicle", "CarAlarmState", 1428));
        int horn = (int)ReadAt<int16_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_cHorn", 1676));
        int hornPattern = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_nHornPattern", 1680));
        int noHorn = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_NoHornCount", 1681));
        uint64_t vehicleFlags = ReadAt<uint64_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_nVehicleFlags", 1376));
        uint32_t autoFlags = ReadAt<uint32_t>(v + (uintptr_t)FieldOffset("CAutomobile", "m_nAutomobileFlags", 2652));
        int suspension = (int)ReadAt<int16_t>(v + (uintptr_t)FieldOffset("CAutomobile", "m_nSuspensionHydraulics", 2656));
        o << "{\"ok\":true,\"valid\":true,\"handle\":" << handle << ",\"model\":" << model
          << ",\"door_lock\":" << doorLock << ",\"alarm\":" << alarm
          << ",\"horn\":" << horn << ",\"horn_pattern\":" << hornPattern << ",\"no_horn\":" << noHorn
          << ",\"vehicle_flags\":" << vehicleFlags << ",\"auto_flags\":" << autoFlags
          << ",\"suspension\":" << suspension
          << ",\"x\":" << JsonNum(x) << ",\"y\":" << JsonNum(y) << ",\"z\":" << JsonNum(z)
          << ",\"health\":" << health << ",\"colour1\":" << c1 << ",\"colour2\":" << c2
          << ",\"colour3\":" << c3 << ",\"colour4\":" << c4 << ",\"comp1\":" << comp1
          << ",\"comp2\":" << comp2 << ",\"nitro\":" << nitro << ",\"upgrades\":[";
        for (int i = 0; i < 15; ++i) {
            if (i) o << ",";
            o << (int)ReadAt<int16_t>(v + (uintptr_t)upOff + (uintptr_t)i * 2);
        }
        int offPhysFlags = FieldOffset("CPhysical", "m_nPhysicalFlags", 96);
        uint32_t physFlags = ReadAt<uint32_t>(v + (uintptr_t)offPhysFlags);
        int offMove = FieldOffset("CPhysical", "m_vecMoveSpeed", 100);
        int offTurn = FieldOffset("CPhysical", "m_vecTurnSpeed", 112);
        int offMass = FieldOffset("CPhysical", "m_fMass", 172);
        float mvx = ReadAt<float>(v + (uintptr_t)offMove + 0);
        float mvy = ReadAt<float>(v + (uintptr_t)offMove + 4);
        float mvz = ReadAt<float>(v + (uintptr_t)offMove + 8);
        float tvx = ReadAt<float>(v + (uintptr_t)offTurn + 0);
        float tvy = ReadAt<float>(v + (uintptr_t)offTurn + 4);
        float tvz = ReadAt<float>(v + (uintptr_t)offTurn + 8);
        float mass = ReadAt<float>(v + (uintptr_t)offMass);
        int matOff = FieldOffset("CEntity", "m_pMat", 24);
        uintptr_t mat = ReadAt<uintptr_t>(v + (uintptr_t)matOff);
        float ax[12] = {};
        if (mat) {
            int mxx = FieldOffset("CMatrix", "xx", 0), myx = FieldOffset("CMatrix", "yx", 4);
            int mzx = FieldOffset("CMatrix", "zx", 8);
            int mxy = FieldOffset("CMatrix", "xy", 16), myy = FieldOffset("CMatrix", "yy", 20);
            int mzy = FieldOffset("CMatrix", "zy", 24);
            int mxz = FieldOffset("CMatrix", "xz", 32), myz = FieldOffset("CMatrix", "yz", 36);
            int mzz = FieldOffset("CMatrix", "zz", 40);
            ax[0] = ReadAt<float>(mat + (uintptr_t)mxx); ax[1] = ReadAt<float>(mat + (uintptr_t)myx); ax[2] = ReadAt<float>(mat + (uintptr_t)mzx);
            ax[3] = ReadAt<float>(mat + (uintptr_t)mxy); ax[4] = ReadAt<float>(mat + (uintptr_t)myy); ax[5] = ReadAt<float>(mat + (uintptr_t)mzy);
            ax[6] = ReadAt<float>(mat + (uintptr_t)mxz); ax[7] = ReadAt<float>(mat + (uintptr_t)myz); ax[8] = ReadAt<float>(mat + (uintptr_t)mzz);
        }
        int canLean = 0;
        if (p) {
            static auto canLeanFn = reinterpret_cast<bool(__fastcall*)(const void*, void*)>(
                SymRelocated("?CanPedLeanOut@CVehicle@@QEBA_NPEAVCPed@@@Z"));
            if (canLeanFn) canLean = canLeanFn((const void*)v, p) ? 1 : 0;
        }
        int maxPass = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_nMaxPassengers", 1508));
        int numPass = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_nNumPassengers", 1504));
        uintptr_t drvPtr = ReadAt<uintptr_t>(v + (uintptr_t)FieldOffset("CVehicle", "pDriver", 1432));
        int drvHandle = drvPtr ? GetPedRefFn((void*)drvPtr) : -1;
        uintptr_t passBase = v + (uintptr_t)FieldOffset("CVehicle", "pPassengers", 1440);
        int infoByte = (int)ReadAt<uint8_t>(v + (uintptr_t)FieldOffset("CEntity", "m_info", 82));
        int status = (infoByte >> 3) & 0x1F;
        int selWeapon = (int)ReadAt<int8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_SelectedWeapon", 1675));
        uint32_t lastShot = ReadAt<uint32_t>(v + (uintptr_t)FieldOffset("CVehicle", "TimeOfLastShotFired", 1604));
        int baseType = (int)ReadAt<int32_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_baseVehicleType", 1820));
        int vehType = (int)ReadAt<int32_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_vehicleType", 1824));
        o << "],\"status\":" << status << ",\"selected_weapon\":" << selWeapon << ",\"last_shot\":" << lastShot
          << ",\"base_type\":" << baseType << ",\"vehicle_type\":" << vehType
          << ",\"max_passengers\":" << maxPass << ",\"num_passengers\":" << numPass
          << ",\"can_lean_out\":" << canLean
          << ",\"driver\":" << drvHandle << ",\"passengers\":[";
        for (int i = 0; i < 8; ++i) {
            if (i) o << ",";
            uintptr_t pp = ReadAt<uintptr_t>(passBase + (uintptr_t)i * sizeof(uintptr_t));
            o << (pp ? GetPedRefFn((void*)pp) : -1);
        }
        o << "]";
        o << ",\"physFlags\":" << physFlags << ",\"mass\":" << JsonNum(mass)
          << ",\"moveSpeed\":[" << JsonNum(mvx) << "," << JsonNum(mvy) << "," << JsonNum(mvz) << "]"
          << ",\"turnSpeed\":[" << JsonNum(tvx) << "," << JsonNum(tvy) << "," << JsonNum(tvz) << "]"
          << ",\"axes\":{\"right\":[" << JsonNum(ax[0]) << "," << JsonNum(ax[1]) << "," << JsonNum(ax[2])
          << "],\"forward\":[" << JsonNum(ax[3]) << "," << JsonNum(ax[4]) << "," << JsonNum(ax[5])
          << "],\"up\":[" << JsonNum(ax[6]) << "," << JsonNum(ax[7]) << "," << JsonNum(ax[8]) << "]}}";
        return o.str();
    }
    if (cmd == "vehicle_mod") {
        int handle = gi("handle", -1), model = gi("model", -1);
        uintptr_t v = VehicleFromHandle(handle);
        if (!v) return ErrJson("invalid vehicle handle");
        if (!LoadVehicleUpgradeNow(model)) return ErrJson("mod model not loaded");
        static auto addUpgrade = reinterpret_cast<int32_t(__fastcall*)(void*, int32_t)>(
            SymRelocated("?AddVehicleUpgrade@CVehicle@@QEAAHH@Z"));
        if (!addUpgrade) return ErrJson("AddVehicleUpgrade symbol not found");
        int result = addUpgrade((void*)v, model);
        return std::string("{\"ok\":true,\"result\":") + std::to_string(result) + "}";
    }
    if (cmd == "vehicle_physics") {
        int handle = gi("handle", -1);
        uintptr_t v = VehicleFromHandle(handle);
        if (!v) return ErrJson("invalid vehicle handle");
        int offFlags = FieldOffset("CPhysical", "m_nPhysicalFlags", 96);
        uint32_t flags = ReadAt<uint32_t>(v + (uintptr_t)offFlags);
        auto setBit = [&](int bit, bool on) {
            if (on) flags |= (1u << bit); else flags &= ~(1u << bit);
        };
        if (args.count("gravity")) setBit(1, gi("gravity", 1) != 0);
        if (args.count("infinite_mass")) {
            bool on = gi("infinite_mass", 1) != 0;
            setBit(2, on); setBit(3, on);
            if (on) setBit(25, true);
        }
        if (args.count("freeze")) {
            bool on = gi("freeze", 1) != 0;
            setBit(13, on);
        }
        if (args.count("unfreezable")) setBit(10, gi("unfreezable", 1) != 0);
        if (args.count("indestructible")) {
            bool on = gi("indestructible", 1) != 0;
            for (int b : {18, 19, 20, 21, 23}) setBit(b, on);
        }
        WriteAt<uint32_t>(v + (uintptr_t)offFlags, flags);
        if (gi("zero_speed", 1) != 0) {
            int offMove = FieldOffset("CPhysical", "m_vecMoveSpeed", 100);
            int offTurn = FieldOffset("CPhysical", "m_vecTurnSpeed", 112);
            for (int k = 0; k < 3; ++k) {
                WriteAt<float>(v + (uintptr_t)offMove + (uintptr_t)k * 4, 0.0f);
                WriteAt<float>(v + (uintptr_t)offTurn + (uintptr_t)k * 4, 0.0f);
            }
        }
        return "{\"ok\":true,\"physical_flags\":" + std::to_string(flags) + "}";
    }
    if (cmd == "vehicle_teleport") {
        int handle = gi("handle", -1);
        float x = gf("x"), y = gf("y"), z = gf("z");
        uintptr_t v = VehicleFromHandle(handle);
        if (!v) return ErrJson("invalid vehicle handle");
        ScriptBuf sb;
        sb.Op(0x00AB).I(handle).F(x).F(y).F(z);
        std::string r = RunHighLevelScript(sb, {});
        if (args.count("heading")) {
            ScriptBuf sh;
            sh.Op(0x0175).I(handle).F(gf("heading"));
            RunScriptBytes(sh.code, false);
        }
        return r;
    }
    if (cmd == "vehicle_colour") {
        int handle = gi("handle", -1);
        uintptr_t v = VehicleFromHandle(handle);
        if (!v) return ErrJson("invalid vehicle handle");
        if (args.count("c1")) WriteAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_colour1", 1388), (uint8_t)gi("c1", 0));
        if (args.count("c2")) WriteAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_colour2", 1389), (uint8_t)gi("c2", 0));
        if (args.count("c3")) WriteAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_colour3", 1390), (uint8_t)gi("c3", 0));
        if (args.count("c4")) WriteAt<uint8_t>(v + (uintptr_t)FieldOffset("CVehicle", "m_colour4", 1391), (uint8_t)gi("c4", 0));
        return "{\"ok\":true}";
    }
    if (cmd == "vehicle_nitro") {
        int handle = gi("handle", -1);
        uintptr_t v = VehicleFromHandle(handle);
        if (!v) return ErrJson("invalid vehicle handle");
        static auto nitroFn = reinterpret_cast<void(__fastcall*)(void*, uint8_t)>(
            SymRelocated("?NitrousControl@CAutomobile@@QEAAXC@Z"));
        if (!nitroFn) return ErrJson("NitrousControl symbol not found");
        nitroFn((void*)v, 1);
        return "{\"ok\":true}";
    }
    if (cmd == "vehicle_paintjob") {
        int handle = gi("handle", -1), value = gi("value", 0);
        uintptr_t v = VehicleFromHandle(handle);
        if (!v) return ErrJson("invalid vehicle handle");
        static auto remapFn = reinterpret_cast<void(__fastcall*)(void*, int)>(
            SymRelocated("?SetRemap@CVehicle@@QEAAXH@Z"));
        if (!remapFn) return ErrJson("SetRemap symbol not found");
        remapFn((void*)v, value);
        return "{\"ok\":true}";
    }
    if (cmd == "leave_vehicle") {
        if (!p || ph < 0) return ErrJson("no player");
        float x, y, z;
        GetEntityPos(p, x, y, z, nullptr);
        ScriptBuf sb;
        sb.Op(0x0362).I(ph).F(x + 2.0f).F(y).F(z);
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "spawn_ped") {
        int pt = gi("pedtype", 4), model = gi("model", -1);
        float x = gf("x"), y = gf("y"), z = gf("z");
        if (!LoadModelNow(model)) return ErrJson("ped model not loaded (status " + std::to_string(ModelStatus(model)) + ")");
        ScriptBuf sb;
        uint16_t out = sb.OutLocal();
        sb.Op(0x009A).I(pt).I(model).F(x).F(y).F(z - 1.0f).Out(out);
        ScriptResult r = RunScriptBytes(sb.code, false);
        if (!r.ok) return ErrJson(r.error);
        return std::string("{\"ok\":true,\"handle\":") + std::to_string(r.locals[out]) + "}";
    }
    if (cmd == "delete_ped") {
        ScriptBuf sb;
        sb.Op(0x009B).I(gi("handle", -1));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "spawn_object") {
        int model = gi("model", -1);
        float x = gf("x"), y = gf("y"), z = gf("z");
        if (!LoadModelNow(model)) return ErrJson("object model not loaded");
        {
            uintptr_t miPtrs = SymRelocated("?ms_modelInfoPtrs@CModelInfo@@0PAPEAVCBaseModelInfo@@A");
            uintptr_t mi = (miPtrs && model >= 0) ? ReadAt<uintptr_t>(miPtrs + (uintptr_t)model * sizeof(void*)) : 0;
            int colOff = FieldOffset("CBaseModelInfo", "m_pColModel", 24);
            if (!mi || !ReadAt<uintptr_t>(mi + (uintptr_t)colOff))
                return ErrJson("object model has no collision model");
        }
        ScriptBuf sb;
        uint16_t out = sb.OutLocal();
        sb.Op(0x0107).I(model).F(x).F(y).F(z).Out(out);
        ScriptResult r = RunScriptBytes(sb.code, false);
        if (!r.ok) return ErrJson(r.error);
        int objHandle = r.locals[out];
        // Clear CEntity::m_nFlags.bHasRoadsignText (bit 24) on spawned map objects:
        // custom road-sign 2D effects can carry stale atomics when spawned/deleted
        // outside their normal map context and crash in RenderRoadsignAtomic.
        {
            uintptr_t poolSym = SymRelocated("?ms_pObjectPool@CPools@@2PEAV?$CPool@VCObject@@VCCutsceneObject@@@@EA");
            if (!poolSym) poolSym = SymRelocated("CPools::ms_pObjectPool");
            uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
            if (pool && objHandle >= 0) {
                uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
                uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
                int32_t size = ReadAt<int32_t>(pool + 16);
                int slot = objHandle >> 8, ref = objHandle & 0xFF;
                if (objects && flags && slot >= 0 && slot < size && ReadAt<uint8_t>(flags + (uintptr_t)slot) == (uint8_t)ref) {
                    int stride = ClassSize("CCutsceneObject", 536);
                    uintptr_t obj = objects + (uintptr_t)slot * (uintptr_t)stride;
                    int offFlags = FieldOffset("CEntity", "m_nFlags", 40);
                    uint32_t nf = ReadAt<uint32_t>(obj + (uintptr_t)offFlags);
                    nf &= ~(1u << 24);
                    WriteAt<uint32_t>(obj + (uintptr_t)offFlags, nf);
                }
            }
        }
        return std::string("{\"ok\":true,\"handle\":") + std::to_string(objHandle) + "}";
    }
    if (cmd == "nearby_objects") {
        float cx = gf("x"), cy = gf("y"), cz = gf("z"), radius = gf("radius", 100.0f);
        uintptr_t poolSym = SymRelocated("?ms_pObjectPool@CPools@@2PEAV?$CPool@VCObject@@VCCutsceneObject@@@@EA");
        if (!poolSym) poolSym = SymRelocated("CPools::ms_pObjectPool");
        uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
        if (!pool) return ErrJson("object pool not found");
        uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
        uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
        int32_t size = ReadAt<int32_t>(pool + 16);
        int stride = ClassSize("CCutsceneObject", 536);
        struct Entry { int slot; int ref; int model; float x, y, z, d, health; };
        std::vector<Entry> found;
        for (int slot = 0; slot < size; ++slot) {
            uint8_t fl = flags ? ReadAt<uint8_t>(flags + (uintptr_t)slot) : 0;
            if (fl & 0x80) continue;
            uintptr_t e = objects + (uintptr_t)slot * (uintptr_t)stride;
            int model = FieldInt((void*)e, "CEntity", "m_nModelIndex", 46) & 0xFFFF;
            if (model <= 0 || model > 30000) continue;
            if (gi("model", -1) >= 0 && model != gi("model", -1)) continue;
            float x, y, z; GetEntityPos((void*)e, x, y, z, nullptr);
            float dx = x - cx, dy = y - cy, dz = z - cz;
            float d = std::sqrt(dx * dx + dy * dy + dz * dz);
            if (d > radius) continue;
            float health = ReadAt<float>(e + (uintptr_t)FieldOffset("CObject", "m_fHealth", 432));
            found.push_back({slot, (int)fl, model, x, y, z, d, health});
        }
        std::sort(found.begin(), found.end(), [](const Entry& a, const Entry& b) { return a.d < b.d; });
        std::ostringstream o;
        o << "{\"ok\":true,\"total\":" << found.size() << ",\"objects\":[";
        int lim = std::min<int>(found.size(), gi("limit", 64));
        for (int i = 0; i < lim; ++i) {
            if (i) o << ",";
            const auto& e = found[i];
            o << "{\"slot\":" << e.slot << ",\"ref\":" << e.ref << ",\"model\":" << e.model
              << ",\"x\":" << JsonNum(e.x) << ",\"y\":" << JsonNum(e.y) << ",\"z\":" << JsonNum(e.z)
              << ",\"distance\":" << JsonNum(e.d) << ",\"health\":" << JsonNum(e.health) << "}";
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "crane_state") {
        uintptr_t ctl = SymRelocated("?PlayerControlsCrane@CRopes@@2HA");
        uintptr_t arr = SymRelocated("?aRopes@CRopes@@2PAVCRope@@A");
        int mode = ctl ? ReadAt<int32_t>(ctl) : -999;
        int stride = ClassSize("CRope", 832);
        int offType = FieldOffset("CRope", "RopeType", 817);
        int offUpdated = FieldOffset("CRope", "bUpdatedThisFrame", 819);
        int offWinch = FieldOffset("CRope", "m_pWinchCarriedObject", 808);
        int offHook = FieldOffset("CRope", "m_pWinchHookObject", 800);
        int offHeight = FieldOffset("CRope", "m_fWinchHeight", 816);
        std::ostringstream o;
        o << "{\"ok\":true,\"control_mode\":" << mode << ",\"ropes\":[";
        bool first = true;
        for (int i = 0; arr && i < 8; ++i) {
            uintptr_t r = arr + (uintptr_t)i * (uintptr_t)stride;
            int type = (int)ReadAt<uint8_t>(r + (uintptr_t)offType);
            if (type == 0) continue;
            if (!first) o << ","; first = false;
            float x = ReadAt<float>(r + 0), y = ReadAt<float>(r + 4), z = ReadAt<float>(r + 8);
            float hx = ReadAt<float>(r + 31 * 12), hy = ReadAt<float>(r + 31 * 12 + 4), hz = ReadAt<float>(r + 31 * 12 + 8);
            uintptr_t hook = ReadAt<uintptr_t>(r + (uintptr_t)offHook);
            int hookModel = hook ? (FieldInt((void*)hook, "CEntity", "m_nModelIndex", 46) & 0xFFFF) : -1;
            float winch = ReadAt<float>(r + (uintptr_t)offHeight);
            o << "{\"index\":" << i << ",\"type\":" << type << ",\"x\":" << JsonNum(x)
              << ",\"y\":" << JsonNum(y) << ",\"z\":" << JsonNum(z)
              << ",\"hook_x\":" << JsonNum(hx) << ",\"hook_y\":" << JsonNum(hy) << ",\"hook_z\":" << JsonNum(hz)
              << ",\"hook_model\":" << hookModel << ",\"winch_height\":" << JsonNum(winch)
              << ",\"carried\":" << (ReadAt<uintptr_t>(r + (uintptr_t)offWinch) ? "true" : "false") << "}";
        }
        o << "]}";
        return o.str();
    }
    if (cmd == "object_info") {
        int objHandle = gi("handle", -1);
        uintptr_t poolSym = SymRelocated("?ms_pObjectPool@CPools@@2PEAV?$CPool@VCObject@@VCCutsceneObject@@@@EA");
        if (!poolSym) poolSym = SymRelocated("CPools::ms_pObjectPool");
        uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
        bool valid = false; int model = 0; float health = 0.0f; uint32_t flags = 0;
        float ox = 0.0f, oy = 0.0f, oz = 0.0f;
        if (pool && objHandle >= 0) {
            uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
            uintptr_t fmap = ReadAt<uintptr_t>(pool + 8);
            int32_t size = ReadAt<int32_t>(pool + 16);
            int slot = objHandle >> 8, ref = objHandle & 0xFF;
            if (objects && fmap && slot >= 0 && slot < size && ReadAt<uint8_t>(fmap + (uintptr_t)slot) == (uint8_t)ref) {
                valid = true;
                uintptr_t obj = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CCutsceneObject", 536);
                model = FieldInt((void*)obj, "CEntity", "m_nModelIndex", 46) & 0xFFFF;
                GetEntityPos((void*)obj, ox, oy, oz, nullptr);
                health = ReadAt<float>(obj + (uintptr_t)FieldOffset("CObject", "m_fHealth", 432));
                flags = ReadAt<uint32_t>(obj + (uintptr_t)FieldOffset("CObject", "m_nObjectFlags", 412));
            }
        }
        std::ostringstream o;
        o << "{\"ok\":true,\"valid\":" << (valid ? "true" : "false") << ",\"handle\":" << objHandle
          << ",\"model\":" << model << ",\"health\":" << JsonNum(health) << ",\"flags\":" << flags
          << ",\"x\":" << JsonNum(ox) << ",\"y\":" << JsonNum(oy) << ",\"z\":" << JsonNum(oz) << "}";
        return o.str();
    }
    if (cmd == "object_cycle") {
        int model = gi("model", -1);
        float x = gf("x"), y = gf("y"), z = gf("z");
        if (model < 0) return ErrJson("object_cycle needs model=");
        if (!LoadModelNow(model)) return ErrJson("object model not loaded");
        {
            uintptr_t miPtrs = SymRelocated("?ms_modelInfoPtrs@CModelInfo@@0PAPEAVCBaseModelInfo@@A");
            uintptr_t mi = (miPtrs && model >= 0) ? ReadAt<uintptr_t>(miPtrs + (uintptr_t)model * sizeof(void*)) : 0;
            int colOff = FieldOffset("CBaseModelInfo", "m_pColModel", 24);
            if (!mi || !ReadAt<uintptr_t>(mi + (uintptr_t)colOff))
                return ErrJson("object model has no collision model");
        }
        ScriptBuf sb;
        uint16_t out = sb.OutLocal();
        sb.Op(0x0107).I(model).F(x).F(y).F(z).Out(out);
        ScriptResult r = RunScriptBytes(sb.code, false);
        if (!r.ok) return ErrJson(r.error);
        int objHandle = r.locals[out];
        {
            uintptr_t poolSym = SymRelocated("?ms_pObjectPool@CPools@@2PEAV?$CPool@VCObject@@VCCutsceneObject@@@@EA");
            if (!poolSym) poolSym = SymRelocated("CPools::ms_pObjectPool");
            uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
            if (pool && objHandle >= 0) {
                uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
                uintptr_t flags = ReadAt<uintptr_t>(pool + 8);
                int32_t size = ReadAt<int32_t>(pool + 16);
                int slot = objHandle >> 8, ref = objHandle & 0xFF;
                if (objects && flags && slot >= 0 && slot < size && ReadAt<uint8_t>(flags + (uintptr_t)slot) == (uint8_t)ref) {
                    uintptr_t obj = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CCutsceneObject", 536);
                    int offFlags = FieldOffset("CEntity", "m_nFlags", 40);
                    uint32_t nf = ReadAt<uint32_t>(obj + (uintptr_t)offFlags);
                    nf &= ~(1u << 24);
                    WriteAt<uint32_t>(obj + (uintptr_t)offFlags, nf);
                }
            }
        }
        ScriptBuf sd;
        sd.Op(0x0108).I(objHandle);
        ScriptResult rd = RunScriptBytes(sd.code, false);
        return std::string("{\"ok\":") + (rd.ok ? "true" : "false") + ",\"handle\":" + std::to_string(objHandle) +
               ",\"delete_ok\":" + (rd.ok ? "true" : "false") + "}";
    }
    if (cmd == "delete_object") {
        ScriptBuf sb;
        sb.Op(0x0108).I(gi("handle", -1));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "spawn_pickup") {
        int model = gi("model", -1), type = gi("type", 2);
        float x = gf("x"), y = gf("y"), z = gf("z");
        if (!LoadModelNow(model)) return ErrJson("pickup model not loaded");
        ScriptBuf sb;
        uint16_t out = sb.OutLocal();
        sb.Op(0x0213).I(model).I(type).F(x).F(y).F(z).Out(out);
        ScriptResult r = RunScriptBytes(sb.code, false);
        if (!r.ok) return ErrJson(r.error);
        return std::string("{\"ok\":true,\"handle\":") + std::to_string(r.locals[out]) + "}";
    }
    if (cmd == "delete_pickup") {
        ScriptBuf sb;
        sb.Op(0x0215).I(gi("handle", -1));
        return RunHighLevelScript(sb, {});
    }
    if (cmd == "background") {
        g_keepForeground = gi("enabled", 1) != 0;
        EnsureForegroundFlag();
        return std::string("{\"ok\":true,\"keep_foreground\":") + (g_keepForeground ? "true" : "false") + "}";
    }
    if (cmd == "vehicle_alarm") {
        int h = gi("handle", -1);
        uintptr_t poolSym = SymRelocated("?ms_pVehiclePool@CPools@@2PEAV?$CPool@VCVehicle@@$$BY0MEA@D@@EA");
        if (!poolSym) poolSym = SymRelocated("CPools::ms_pVehiclePool");
        uintptr_t pool = poolSym ? ReadAt<uintptr_t>(poolSym) : 0;
        if (!pool || h < 0) return ErrJson("vehicle pool unavailable");
        uintptr_t objects = ReadAt<uintptr_t>(pool + 0);
        uintptr_t fmap = ReadAt<uintptr_t>(pool + 8);
        int32_t size = ReadAt<int32_t>(pool + 16);
        int slot = h >> 8, ref = h & 0xFF;
        if (!objects || !fmap || slot < 0 || slot >= size || ReadAt<uint8_t>(fmap + (uintptr_t)slot) != (uint8_t)ref)
            return ErrJson("vehicle handle not found");
        uintptr_t v = objects + (uintptr_t)slot * (uintptr_t)ClassSize("CPlane", 3136);
        uintptr_t a = v + (uintptr_t)FieldOffset("CVehicle", "CarAlarmState", 1428);
        if (args.count("state")) WriteAt<uint16_t>(a, (uint16_t)gi("state", 0));
        return std::string("{\"ok\":true,\"alarm\":") + std::to_string((int)ReadAt<uint16_t>(a)) + "}";
    }
    if (cmd == "window_pos") {
        if (!g_gameHwnd || !IsWindow(g_gameHwnd)) return ErrJson("game window not found");
        int x = gi("x", 0), y = gi("y", 0);
        RECT rc{};
        GetWindowRect(g_gameHwnd, &rc);
        int w = args.count("w") ? gi("w", 0) : (rc.right - rc.left);
        int h = args.count("h") ? gi("h", 0) : (rc.bottom - rc.top);
        g_winTargetSet = true; g_winTargetX = x; g_winTargetY = y; g_winTargetW = w; g_winTargetH = h; g_winTargetLast = GetTickCount();
        g_winTargetApplying = true;
        BOOL ok = SetWindowPos(g_gameHwnd, nullptr, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE);
        g_winTargetApplying = false;
        std::ostringstream o;
        o << "{\"ok\":" << (ok ? "true" : "false") << ",\"x\":" << x << ",\"y\":" << y
          << ",\"w\":" << w << ",\"h\":" << h << "}";
        return o.str();
    }
    if (cmd == "window_rect") {
        if (!g_gameHwnd || !IsWindow(g_gameHwnd)) return ErrJson("game window not found");
        RECT rc{};
        GetWindowRect(g_gameHwnd, &rc);
        std::ostringstream o;
        o << "{\"ok\":true,\"x\":" << rc.left << ",\"y\":" << rc.top << ",\"w\":" << (rc.right - rc.left)
          << ",\"h\":" << (rc.bottom - rc.top) << ",\"target_locked\":" << (g_winTargetSet ? "true" : "false") << "}";
        return o.str();
    }
    if (cmd == "quit") {
        // let the response flush before ending; caller can also TerminateProcess
        return "{\"ok\":true,\"quitting\":true}";
    }
    return ErrJson("unknown command: " + cmd);
}

LRESULT CALLBACK ToolkitWndProc(HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam) {
    if (g_winTargetSet && !g_winTargetApplying && hwnd && IsWindow(hwnd)) {
        uint32_t now = GetTickCount();
        if (now - g_winTargetLast > 180) {
            g_winTargetLast = now;
            RECT rc{};
            if (GetWindowRect(hwnd, &rc) && (rc.left != g_winTargetX || rc.top != g_winTargetY ||
                (rc.right - rc.left) != g_winTargetW || (rc.bottom - rc.top) != g_winTargetH)) {
                g_winTargetApplying = true;
                SetWindowPos(hwnd, nullptr, g_winTargetX, g_winTargetY, g_winTargetW, g_winTargetH,
                             SWP_NOZORDER | SWP_NOACTIVATE | SWP_NOSENDCHANGING);
                g_winTargetApplying = false;
            }
        }
    }
    if (g_keepForeground && (msg == WM_ACTIVATE || msg == WM_KILLFOCUS)) {
        if (msg != WM_ACTIVATE || LOWORD(wparam) == WA_INACTIVE) {
            EnsureForegroundFlag();
            return 0;
        }
    }
    if (msg == WM_TIMER && wparam == kMarkerTimerId) {
        PlaceMarkersNow();
        return 0;
    }
    if (msg == WM_TOOLKIT_RUN) {
        EnsureForegroundFlag();
        std::string request;
        {
            std::lock_guard<std::mutex> lock(g_pendingMx);
            if (!g_pending) return 0;
            request = g_pending->request;
        }
        std::string response = HandleCommand(request);
        {
            std::lock_guard<std::mutex> lock(g_pendingMx);
            if (g_pending) {
                g_pending->response = response;
                g_pending->done = true;
            }
        }
        g_pendingCv.notify_all();
        return 0;
    }
    return g_origWndProc ? CallWindowProcW(g_origWndProc, hwnd, msg, wparam, lparam) : DefWindowProcW(hwnd, msg, wparam, lparam);
}

void EnsureGameWindowHook();

std::string RunOnGameThread(const std::string& request, int timeoutMs) {
    EnsureGameWindowHook();
    if (!g_gameHwnd || !IsWindow(g_gameHwnd)) return ErrJson("game window not available");
    Pending p;
    p.request = request;
    {
        std::lock_guard<std::mutex> lock(g_pendingMx);
        g_pending = &p;
    }
    if (!PostMessageW(g_gameHwnd, WM_TOOLKIT_RUN, 0, 0)) {
        {
            std::lock_guard<std::mutex> lock(g_pendingMx);
            g_pending = nullptr;
        }
        EnsureGameWindowHook();
        if (!g_gameHwnd || !IsWindow(g_gameHwnd)) return ErrJson("PostMessage failed: window unavailable");
        {
            std::lock_guard<std::mutex> lock(g_pendingMx);
            g_pending = &p;
        }
        if (!PostMessageW(g_gameHwnd, WM_TOOLKIT_RUN, 0, 0)) {
            std::lock_guard<std::mutex> lock(g_pendingMx);
            g_pending = nullptr;
            return ErrJson("PostMessage failed");
        }
    }
    std::unique_lock<std::mutex> lock(g_pendingMx);
    if (!g_pendingCv.wait_for(lock, std::chrono::milliseconds(timeoutMs), [&] { return p.done; })) {
        g_pending = nullptr;
        return ErrJson("game thread timeout");
    }
    g_pending = nullptr;
    return p.response;
}

struct FindWindowData {
    DWORD pid;
    HWND best;
    LONG bestArea;
};
BOOL CALLBACK EnumProcFindGame(HWND hwnd, LPARAM lparam) {
    auto* data = reinterpret_cast<FindWindowData*>(lparam);
    DWORD pid = 0;
    GetWindowThreadProcessId(hwnd, &pid);
    if (pid != data->pid) return TRUE;
    char title[256] = {};
    GetWindowTextA(hwnd, title, sizeof(title) - 1);
    RECT r{};
    if (!GetClientRect(hwnd, &r)) return TRUE;
    LONG area = (r.right - r.left) * (r.bottom - r.top);
    if (area < 10000) return TRUE;
    char cls[256] = {};
    GetClassNameA(hwnd, cls, sizeof(cls) - 1);
    // The real game window uses the registered AppClassName; ignore dialogs,
    // splash screens, IME and helper windows that may appear during startup.
    bool gameClass = strncmp(cls, "Grand theft auto San Andreas", 28) == 0;
    if (!gameClass) return TRUE;
    bool gta = strstr(title, "GTA") != nullptr;
    if (data->best == nullptr || (gta && data->bestArea < 0) || (gta == (data->bestArea < 0) && area > data->bestArea)) {
        data->best = hwnd;
        data->bestArea = gta ? -area : area;
    }
    return TRUE;
}

HWND FindGameWindow() {
    FindWindowData data{GetCurrentProcessId(), nullptr, 0};
    EnumWindows(EnumProcFindGame, (LPARAM)&data);
    return data.best;
}

// SA:COOP's partner world load calls CGame::ShutDownForRestart, which recreates the game
// window. Re-find and subclass the current window on every dispatch so the toolkit keeps
// working across a multiplayer world reload.
void EnsureGameWindowHook() {
    HWND hwnd = FindGameWindow();
    if (!hwnd && g_gameHwnd && IsWindow(g_gameHwnd)) hwnd = g_gameHwnd;
    if (!hwnd) {
        g_gameHwnd = nullptr;
        return;
    }
    // Only hook when the game window handle changes (world reload / restart recreates it).
    // Other plugins may subclass on top of us; re-hooking an unchanged window would create
    // a WndProc cycle. When they subclass after us, our proc stays in their chain and still
    // receives WM_TOOLKIT_RUN.
    if (hwnd == g_gameHwnd && IsWindow(g_gameHwnd)) return;
    WNDPROC orig = (WNDPROC)SetWindowLongPtrW(hwnd, GWLP_WNDPROC, (LONG_PTR)ToolkitWndProc);
    if (!orig) {
        Log("SetWindowLongPtr failed for hwnd 0x%llX err %lu", (unsigned long long)(uintptr_t)hwnd, GetLastError());
        return;
    }
    g_gameHwnd = hwnd;
    g_origWndProc = orig;
    char cls[128] = {}, title[128] = {};
    GetClassNameA(hwnd, cls, sizeof(cls) - 1);
    GetWindowTextA(hwnd, title, sizeof(title) - 1);
    Log("hooked game window 0x%llX (orig wndproc 0x%llX class=%s title=%s)", (unsigned long long)(uintptr_t)hwnd,
        (unsigned long long)(uintptr_t)orig, cls, title);
}

bool SendAll(SOCKET s, const char* data, size_t len) {
    size_t sent = 0;
    while (sent < len) {
        int n = send(s, data + sent, (int)(len - sent), 0);
        if (n <= 0) return false;
        sent += (size_t)n;
    }
    return true;
}

void ServeClient(SOCKET client) {
    std::string buf;
    char tmp[4096];
    while (true) {
        int n = recv(client, tmp, sizeof(tmp), 0);
        if (n <= 0) break;
        buf.append(tmp, (size_t)n);
        size_t nl;
        while ((nl = buf.find('\n')) != std::string::npos) {
            std::string line = Trim(buf.substr(0, nl));
            buf.erase(0, nl + 1);
            if (line.empty()) continue;
            std::string response = RunOnGameThread(line, 20000);
            response += "\n";
            if (!SendAll(client, response.data(), response.size())) return;
        }
    }
}

void InitAndServe() {
    DiscoverMetadata();
    Log("gta_toolkit %s starting in pid %lu", kVersion, (unsigned long)GetCurrentProcessId());
    HWND hwnd = nullptr;
    for (int i = 0; i < 600 && !hwnd; ++i) {
        hwnd = FindGameWindow();
        if (!hwnd) Sleep(100);
    }
    if (!hwnd) {
        Log("game window not found; toolkit idle");
        return;
    }
    EnsureGameWindowHook();

    WSADATA wsa{};
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
        Log("WSAStartup failed");
        return;
    }
    int port = kDefaultPort;
    std::string portEnv = GetEnvA("GTA_TOOLKIT_PORT");
    if (!portEnv.empty()) port = atoi(portEnv.c_str());
    SOCKET listener = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (listener == INVALID_SOCKET) {
        Log("socket failed: %d", WSAGetLastError());
        return;
    }
    int yes = 1;
    setsockopt(listener, SOL_SOCKET, SO_REUSEADDR, (const char*)&yes, sizeof(yes));
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    addr.sin_port = htons((u_short)port);
    if (bind(listener, (sockaddr*)&addr, sizeof(addr)) == SOCKET_ERROR) {
        Log("bind 127.0.0.1:%d failed: %d", port, WSAGetLastError());
        closesocket(listener);
        return;
    }
    if (listen(listener, 4) == SOCKET_ERROR) {
        Log("listen failed: %d", WSAGetLastError());
        closesocket(listener);
        return;
    }
    Log("listening on 127.0.0.1:%d", port);
    while (true) {
        SOCKET client = accept(listener, nullptr, nullptr);
        if (client == INVALID_SOCKET) {
            Sleep(100);
            continue;
        }
        Log("client connected");
        ServeClient(client);
        closesocket(client);
        Log("client disconnected");
    }
}

DWORD WINAPI InitThread(LPVOID) {
    InitAndServe();
    return 0;
}

}  // namespace

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        g_hSelf = module;
        DisableThreadLibraryCalls(module);
        HANDLE th = CreateThread(nullptr, 0, InitThread, nullptr, 0, nullptr);
        if (th) CloseHandle(th);
    }
    return TRUE;
}
