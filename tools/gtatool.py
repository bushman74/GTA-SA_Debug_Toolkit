#!/usr/bin/env python3
"""gta_toolkit Python client, injector and SCM command builder.

The DLL is injected into gta_sa.exe and exposes a line protocol on 127.0.0.1;
commands run on the game's window thread and call the GTA script VM / memory
directly. No keyboard or mouse input is generated.
"""
from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes as wt
import json
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_PORT = int(os.environ.get("GTA_TOOLKIT_PORT", "56565"))
DEFAULT_GAME = Path(os.environ.get("GTA_TOOLKIT_GAME_DIR", str(Path(__file__).resolve().parents[2] / "test_game_x64_v050")))
DEFAULT_SA_INI = Path(os.environ.get("GTA_TOOLKIT_SA_INI", str(Path(__file__).resolve().parents[2] / "ud_v050_host" / "GTA San Andreas User Files" / "sa.ini")))
DEFAULT_DLL = Path(__file__).resolve().parent.parent / "build" / "gta_toolkit.dll"

# ---------------------------------------------------------------------------
# SCM bytecode builder (same encoding as CRunningScript::CollectParameters)
# ---------------------------------------------------------------------------
class ScriptBuilder:
    ARG_VALUE = 0x01
    ARG_GLOBAL = 0x02
    ARG_LOCAL = 0x03
    ARG_VALUE8 = 0x04
    ARG_VALUE16 = 0x05
    ARG_FLOAT = 0x06
    ARG_STRING = 0x0E
    ARG_SHORT_STRING = 0x09

    def __init__(self) -> None:
        self.code = bytearray()
        self.next_local = 0

    def op(self, opcode: int) -> "ScriptBuilder":
        self.code += struct.pack("<H", opcode & 0xFFFF)
        return self

    def raw(self, data: bytes) -> "ScriptBuilder":
        self.code += data
        return self

    def i(self, value: int) -> "ScriptBuilder":
        self.code.append(self.ARG_VALUE)
        self.code += struct.pack("<i", int(value))
        return self

    def f(self, value: float) -> "ScriptBuilder":
        self.code.append(self.ARG_FLOAT)
        self.code += struct.pack("<f", float(value))
        return self

    def s(self, text: str | bytes) -> "ScriptBuilder":
        data = text.encode("ascii") if isinstance(text, str) else text
        data = data[:23]
        self.code.append(self.ARG_STRING)
        self.code.append(len(data))
        self.code += data
        return self

    def s8(self, text: str | bytes) -> "ScriptBuilder":
        data = text.encode("ascii") if isinstance(text, str) else text
        self.code.append(self.ARG_SHORT_STRING)
        self.code += data[:8].ljust(8, b"\0")
        return self

    def local_out(self) -> int:
        idx = self.next_local
        self.next_local += 1
        return idx

    def out(self, index: int) -> "ScriptBuilder":
        self.code.append(self.ARG_LOCAL)
        self.code += struct.pack("<H", index)
        return self

    def l(self, index: int) -> "ScriptBuilder":
        """Pass a local variable as an input argument (its current value)."""
        self.code.append(self.ARG_LOCAL)
        self.code += struct.pack("<H", index)
        return self

    def end(self) -> "ScriptBuilder":
        self.code.append(0)
        return self

    def hex(self) -> str:
        return self.code.hex()


# ---------------------------------------------------------------------------
# Win32 injector / process launcher
# ---------------------------------------------------------------------------
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_user32 = ctypes.windll.user32
_ntdll = ctypes.WinDLL("ntdll")
_kernel32.CreateProcessW.argtypes = [wt.LPCWSTR, wt.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wt.BOOL, wt.DWORD, ctypes.c_void_p, wt.LPCWSTR, ctypes.c_void_p, ctypes.c_void_p]
_kernel32.CreateProcessW.restype = wt.BOOL
_kernel32.VirtualAllocEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD, wt.DWORD]
_kernel32.VirtualAllocEx.restype = ctypes.c_void_p
_kernel32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_kernel32.WriteProcessMemory.restype = wt.BOOL
_kernel32.VirtualFreeEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wt.DWORD]
_kernel32.VirtualFreeEx.restype = wt.BOOL
_kernel32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
_kernel32.GetModuleHandleW.restype = wt.HMODULE
_kernel32.GetProcAddress.argtypes = [wt.HMODULE, ctypes.c_char_p]
_kernel32.GetProcAddress.restype = ctypes.c_void_p
_kernel32.CreateRemoteThread.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p]
_kernel32.CreateRemoteThread.restype = wt.HANDLE
_kernel32.WaitForSingleObject.argtypes = [wt.HANDLE, wt.DWORD]
_kernel32.WaitForSingleObject.restype = wt.DWORD
_kernel32.GetExitCodeThread.argtypes = [wt.HANDLE, ctypes.POINTER(wt.DWORD)]
_kernel32.GetExitCodeThread.restype = wt.BOOL
_kernel32.ResumeThread.argtypes = [wt.HANDLE]
_kernel32.ResumeThread.restype = wt.DWORD
_kernel32.CloseHandle.argtypes = [wt.HANDLE]
_kernel32.CloseHandle.restype = wt.BOOL
_kernel32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
_kernel32.TerminateProcess.restype = wt.BOOL
_kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_kernel32.OpenProcess.restype = wt.HANDLE
_kernel32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_kernel32.ReadProcessMemory.restype = wt.BOOL

MEM_COMMIT = 0x1000
MEM_RESERVE = 0x2000
MEM_RELEASE = 0x8000
PAGE_READWRITE = 0x04
CREATE_SUSPENDED = 0x00000004
PROCESS_ALL_ACCESS = 0x001F0FFF


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wt.DWORD), ("lpReserved", wt.LPWSTR), ("lpDesktop", wt.LPWSTR), ("lpTitle", wt.LPWSTR),
        ("dwX", wt.DWORD), ("dwY", wt.DWORD), ("dwXSize", wt.DWORD), ("dwYSize", wt.DWORD),
        ("dwXCountChars", wt.DWORD), ("dwYCountChars", wt.DWORD), ("dwFillAttribute", wt.DWORD),
        ("dwFlags", wt.DWORD), ("wShowWindow", wt.WORD), ("cbReserved2", wt.WORD),
        ("lpReserved2", ctypes.c_void_p), ("hStdInput", wt.HANDLE), ("hStdOutput", wt.HANDLE), ("hStdError", wt.HANDLE),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [("hProcess", wt.HANDLE), ("hThread", wt.HANDLE), ("dwProcessId", wt.DWORD), ("dwThreadId", wt.DWORD)]


def _inject_into_process(process_handle: int, dll_path: Path) -> bool:
    dll_wide = str(dll_path.resolve()).encode("utf-16-le") + b"\0\0"
    remote = _kernel32.VirtualAllocEx(process_handle, None, len(dll_wide), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)
    if not remote:
        raise OSError(f"VirtualAllocEx failed: {ctypes.get_last_error()}")
    written = ctypes.c_size_t(0)
    if not _kernel32.WriteProcessMemory(process_handle, remote, dll_wide, len(dll_wide), ctypes.byref(written)) or written.value != len(dll_wide):
        _kernel32.VirtualFreeEx(process_handle, remote, 0, MEM_RELEASE)
        raise OSError(f"WriteProcessMemory failed: {ctypes.get_last_error()}")
    kernel = _kernel32.GetModuleHandleW("kernel32.dll")
    load_library = _kernel32.GetProcAddress(kernel, b"LoadLibraryW")
    if not load_library:
        _kernel32.VirtualFreeEx(process_handle, remote, 0, MEM_RELEASE)
        raise OSError("LoadLibraryW not found")
    thread = _kernel32.CreateRemoteThread(process_handle, None, 0, load_library, remote, 0, None)
    if not thread:
        _kernel32.VirtualFreeEx(process_handle, remote, 0, MEM_RELEASE)
        raise OSError(f"CreateRemoteThread failed: {ctypes.get_last_error()}")
    _kernel32.WaitForSingleObject(thread, 15000)
    code = wt.DWORD(0)
    ok = bool(_kernel32.GetExitCodeThread(thread, ctypes.byref(code)) and code.value != 0)
    _kernel32.CloseHandle(thread)
    _kernel32.VirtualFreeEx(process_handle, remote, 0, MEM_RELEASE)
    if not ok:
        raise OSError("LoadLibraryW in the game process failed")
    return True


class _PROCESS_BASIC_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("ExitStatus", ctypes.c_long),
        ("PebBaseAddress", ctypes.c_void_p),
        ("AffinityMask", ctypes.c_void_p),
        ("BasePriority", ctypes.c_long),
        ("UniqueProcessId", ctypes.c_void_p),
        ("InheritedFromUniqueProcessId", ctypes.c_void_p),
    ]


def _module_base(process_handle: int) -> int:
    pbi = _PROCESS_BASIC_INFORMATION()
    status = _ntdll.NtQueryInformationProcess(process_handle, 0, ctypes.byref(pbi), ctypes.sizeof(pbi), None)
    if status != 0 or not pbi.PebBaseAddress:
        raise OSError(f"NtQueryInformationProcess failed: 0x{status & 0xFFFFFFFF:x}")
    base = ctypes.c_uint64(0)
    read = ctypes.c_size_t(0)
    peb = int(pbi.PebBaseAddress)
    # x64 PEB.ImageBaseAddress is at offset 0x10.
    if not _kernel32.ReadProcessMemory(process_handle, ctypes.c_void_p(peb + 0x10), ctypes.byref(base), ctypes.sizeof(base), ctypes.byref(read)):
        raise OSError(f"ReadProcessMemory PEB failed: {ctypes.get_last_error()}")
    return int(base.value)


def _patch_app_class_name(process_handle: int, game_dir: Path, tag: str) -> bool:
    """Give a process a unique AppClassName so sa_modern's isAlreadyRunning allows parallel instances."""
    sym_path = game_dir / "gta_sa.symbols.txt"
    if not sym_path.exists():
        return False
    header_base = None
    sym_addr = None
    for line in sym_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if line.startswith("#") and "base 0x" in line:
            try:
                header_base = int(line.split("base 0x", 1)[1].split(",", 1)[0].split()[0], 16)
            except Exception:
                pass
            continue
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "AppClassName":
            try:
                sym_addr = int(parts[0], 16)
            except Exception:
                pass
            break
    if header_base is None or sym_addr is None:
        return False
    target = _module_base(process_handle) + (sym_addr - header_base)
    text = f"Grand theft auto San Andreas - {tag}\0".encode("ascii")
    remote = _kernel32.VirtualAllocEx(process_handle, None, len(text), MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE)
    if not remote:
        return False
    written = ctypes.c_size_t(0)
    if not _kernel32.WriteProcessMemory(process_handle, remote, text, len(text), ctypes.byref(written)):
        _kernel32.VirtualFreeEx(process_handle, remote, 0, MEM_RELEASE)
        return False
    ptr = ctypes.c_uint64(remote)
    if not _kernel32.WriteProcessMemory(process_handle, target, ctypes.byref(ptr), ctypes.sizeof(ptr), ctypes.byref(written)):
        return False
    return True


def archive_crash_reports(sa_ini: Path | None = None, runtime: Path | None = None) -> int:
    """Move sa_modern crash-*.txt/.dmp files out of the user folder before launching."""
    sa_ini = Path(sa_ini or DEFAULT_SA_INI)
    if runtime is None:
        runtime = Path(os.environ.get("GTA_TOOLKIT_RUNTIME", str(DEFAULT_DLL.parent.parent / "runtime")))
    folder = sa_ini.parent
    dest = runtime / "crash_archive"
    moved = 0
    if not folder.exists():
        return 0
    for pat in ("crash-*.txt", "crash-*.dmp"):
        for f in folder.glob(pat):
            try:
                dest.mkdir(parents=True, exist_ok=True)
                target = dest / f.name
                if target.exists():
                    target = dest / f"{f.stem}_{time.time_ns()}{f.suffix}"
                f.replace(target)
                moved += 1
            except Exception:
                pass
    return moved


def accept_device_selection(title_needle: str = "device selection") -> bool:
    """Dismiss sa_modern's startup Device Selection dialog via its own window messages (no OS input)."""
    user32 = ctypes.windll.user32
    found = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    def cb(hwnd, _lparam):
        n = user32.GetWindowTextLengthW(hwnd)
        if n > 0:
            buf = ctypes.create_unicode_buffer(n + 1)
            user32.GetWindowTextW(hwnd, buf, n + 1)
            if title_needle.lower() in buf.value.lower():
                found.append(hwnd)
        return True
    user32.EnumWindows(WNDENUMPROC(cb), 0)
    for hwnd in found:
        user32.PostMessageW(hwnd, 0x0111, 1, 0)  # WM_COMMAND IDOK
        user32.PostMessageW(hwnd, 0x0100, 0x0D, 0)  # WM_KEYDOWN VK_RETURN
        user32.PostMessageW(hwnd, 0x0101, 0x0D, 0)  # WM_KEYUP VK_RETURN
    return bool(found)


def kill_test_processes(path_needle: str = "test_game_x64_v050") -> int:
    """Terminate only gta_sa.exe processes whose executable path contains path_needle."""
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name='gta_sa.exe'\" | "
           f"Where-Object {{$_.ExecutablePath -like '*{path_needle}*'}} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}")
    try:
        subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, timeout=15)
    except Exception:
        pass
    return 0


def wait_for_menu(tool: "Tool", timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            ms = tool.menu_state()
            if ms.get("active") and ms.get("textures_loaded"):
                return True
        except Exception:
            pass
        accept_device_selection()
        time.sleep(0.2)
    return False


def launch_ready(game_dir: Path = DEFAULT_GAME, dll: Path = DEFAULT_DLL, port: int = DEFAULT_PORT,
                 timeout: float = 45.0, tries: int = 3, new_game: bool = True,
                 started_msg: bool = True) -> tuple[int, "Client", "Tool"]:
    """Bounded launch/retry helper: launch, dismiss Device Selection, wait menu, new_game, wait player + freeplay.
    Every attempt is terminated on failure; total wall time is capped by tries * per-attempt timeout."""
    last = None
    for attempt in range(max(1, tries)):
        pid = 0
        client = None
        try:
            pid, p = launch(Path(game_dir), Path(dll), int(port), timeout=timeout, clear_crash_reports=False)
            client = connect(p, timeout=min(20.0, max(5.0, timeout)))
            tool = Tool(client)
            time.sleep(0.6)
            if not wait_for_menu(tool, timeout=15.0):
                # some test builds/menus are hidden; a device dialog is the usual blocker
                raise RuntimeError("main menu did not become active")
            if new_game:
                tool.new_game()
                deadline = time.time() + 45.0
                while time.time() < deadline:
                    if tool.state().get("player"):
                        break
                    time.sleep(0.25)
                else:
                    raise RuntimeError("player never became ready")
                tool.wait_freeplay()
                time.sleep(0.3)
            return pid, client, tool
        except Exception as e:
            last = repr(e)
            if client:
                try:
                    client.close()
                except Exception:
                    pass
            if pid:
                terminate_pid(pid)
            time.sleep(0.8)
    raise RuntimeError(f"launch_ready failed after {tries} tries: {last}")


def launch(game_dir: Path = DEFAULT_GAME, dll: Path = DEFAULT_DLL, port: int = DEFAULT_PORT, timeout: float = 60.0, extra_args: list[str] | None = None, multi_instance: bool = True, window_pos: tuple[int, int] | None = None, clear_crash_reports: bool = True) -> tuple[int, int]:
    """Start gta_sa.exe cleanly (no SA:COOP), inject the toolkit DLL and wait for ping."""
    game_dir = Path(game_dir)
    if clear_crash_reports:
        archive_crash_reports()
    exe = game_dir / "gta_sa.exe"
    if not exe.exists():
        raise FileNotFoundError(exe)
    if not Path(dll).exists():
        raise FileNotFoundError(dll)
    cmdline = subprocess.list2cmdline([str(exe)] + (extra_args or []))
    command = ctypes.create_unicode_buffer(cmdline)
    si = STARTUPINFOW()
    si.cb = ctypes.sizeof(STARTUPINFOW)
    pi = PROCESS_INFORMATION()
    renderer = os.environ.get("GTA_TOOLKIT_RENDERER", "d3d9")
    env_keys = ("GTA_TOOLKIT_PORT", "GTASA_PORT_NO_MESSAGE_BOX", "GTASA_RENDERER")
    env_backup = {k: os.environ.get(k) for k in env_keys}
    os.environ["GTA_TOOLKIT_PORT"] = str(port)
    os.environ["GTASA_PORT_NO_MESSAGE_BOX"] = "1"
    os.environ["GTASA_RENDERER"] = renderer
    try:
        if not _kernel32.CreateProcessW(str(exe), command, None, None, False, CREATE_SUSPENDED, None, str(game_dir), ctypes.byref(si), ctypes.byref(pi)):
            raise OSError(f"CreateProcessW failed: {ctypes.get_last_error()}")
    finally:
        for k, v in env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    try:
        if multi_instance:
            _patch_app_class_name(pi.hProcess, game_dir, f"{port}-{int(pi.dwProcessId)}")
        _inject_into_process(pi.hProcess, Path(dll))
        _kernel32.ResumeThread(pi.hThread)
    finally:
        _kernel32.CloseHandle(pi.hThread)
    pid = int(pi.dwProcessId)
    _kernel32.CloseHandle(pi.hProcess)
    # Wait for the toolkit server to answer.
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            c = Client(port=port, timeout=2.0)
            try:
                if c.request("ping").get("pong"):
                    if window_pos is not None:
                        try:
                            c.request("window_pos", x=int(window_pos[0]), y=int(window_pos[1]))
                        except Exception:
                            pass
                    elif os.environ.get("GTA_TOOLKIT_WINDOW_SLOT") is not None:
                        try:
                            slot = int(os.environ.get("GTA_TOOLKIT_WINDOW_SLOT", "0"))
                            class _RECT(ctypes.Structure):
                                _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]
                            rc = _RECT()
                            if not _user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rc), 0) or rc.right <= rc.left or rc.bottom <= rc.top:
                                rc.left = 0; rc.top = 0
                                rc.right = int(_user32.GetSystemMetrics(0) or 1920)
                                rc.bottom = int(_user32.GetSystemMetrics(1) or 1080)
                            areaw = rc.right - rc.left; areah = rc.bottom - rc.top
                            cols = 4; rows = 3
                            cw = areaw // cols; ch = areah // rows
                            gap = 2
                            ww = max(240, cw - gap); hh = max(180, ch - gap)
                            wx = rc.left + (slot % cols) * cw + gap // 2
                            wy = rc.top + (slot // cols) * ch + gap // 2
                            c.request("window_pos", x=wx, y=wy, w=ww, h=hh)
                        except Exception:
                            pass
                    return pid, port
            finally:
                c.close()
        except Exception as e:
            last = e
        time.sleep(0.25)
    terminate_pid(pid)
    raise TimeoutError(f"toolkit did not answer on port {port}: {last!r}")


def terminate_pid(pid: int) -> None:
    h = _kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, int(pid))
    if h:
        _kernel32.TerminateProcess(h, 1)
        _kernel32.CloseHandle(h)


# ---------------------------------------------------------------------------
# Client / tool API
# ---------------------------------------------------------------------------
class Client:
    def __init__(self, host: str = "127.0.0.1", port: int = DEFAULT_PORT, timeout: float = 20.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.file = self.sock.makefile("rb")

    def close(self) -> None:
        try:
            self.file.close()
        finally:
            self.sock.close()

    def request_line(self, line: str) -> dict:
        self.sock.sendall((line.strip() + "\n").encode("utf-8"))
        raw = self.file.readline()
        if not raw:
            raise ConnectionError("toolkit closed connection")
        return json.loads(raw.decode("utf-8"))

    def request(self, command: str, **kwargs) -> dict:
        parts = [command]
        for key, value in kwargs.items():
            if value is None:
                continue
            if isinstance(value, bool):
                value = 1 if value else 0
            parts.append(f"{key}={value}")
        return self.request_line(" ".join(parts))

    def state(self) -> dict:
        return self.request("state")

    def info(self) -> dict:
        return self.request("info")


class Tool:
    def __init__(self, client: Client):
        self.c = client

    def __getattr__(self, name):
        return getattr(self.c, name)

    def script(self, builder: ScriptBuilder, mission: bool = False) -> dict:
        return self.c.request("script", hex=builder.hex(), mission=mission)

    def teleport(self, x: float, y: float, z: float, area: int = 0) -> dict:
        return self.c.request("teleport", x=x, y=y, z=z, area=area)

    def set_health(self, value: int) -> dict:
        return self.c.request("set_health", value=value)

    def set_heading(self, degrees: float) -> dict:
        return self.c.request("set_heading", degrees=degrees)

    def give_weapon(self, weapon: int, ammo: int = 9999) -> dict:
        return self.c.request("give_weapon", weapon=weapon, ammo=ammo)

    def select_weapon(self, weapon: int) -> dict:
        return self.c.request("select_weapon", weapon=weapon)

    def spawn_vehicle(self, model: int, x: float, y: float, z: float, heading: float | None = None) -> dict:
        kw = dict(model=model, x=x, y=y, z=z)
        if heading is not None:
            kw["heading"] = heading
        # Under heavy multi-instance disk/streaming load, a model request can need another frame
        # before the streaming thread marks it loaded; retry the same command with a short pause.
        r = {}
        for attempt in range(5):
            r = self.c.request("spawn_vehicle", **kw)
            if r.get("ok") or "not loaded" not in str(r.get("error", "")):
                return r
            time.sleep(0.08 * (attempt + 1))
        return r

    def warp_vehicle(self, handle: int) -> dict:
        return self.c.request("warp_vehicle", handle=handle)

    def warp_passenger(self, handle: int, seat: int = 0) -> dict:
        return self.c.request("warp_passenger", handle=handle, seat=seat)

    def leave_vehicle(self) -> dict:
        return self.c.request("leave_vehicle")

    def delete_vehicle(self, handle: int) -> dict:
        return self.c.request("delete_vehicle", handle=handle)

    def nearby_peds(self, x: float, y: float, z: float, radius: float = 50.0, limit: int = 64, model: int | None = None) -> dict:
        kw = {"x": x, "y": y, "z": z, "radius": radius, "limit": limit}
        if model is not None: kw["model"] = model
        return self.c.request("nearby_peds", **kw)

    def nearby_vehicles(self, x: float, y: float, z: float, radius: float = 50.0, limit: int = 64, model: int | None = None) -> dict:
        kw = {"x": x, "y": y, "z": z, "radius": radius, "limit": limit}
        if model is not None: kw["model"] = model
        return self.c.request("nearby_vehicles", **kw)

    def brain_list(self) -> dict:
        return self.c.request("brain_list")

    def start_brain(self, index: int | None = None, name: str | None = None, attractor: int = 0,
                    model: int | None = None, x: float | None = None, y: float | None = None,
                    z: float | None = None, start_script: int | None = None) -> dict:
        kw = {"attractor": attractor}
        if start_script is not None: kw["start_script"] = start_script
        if index is not None:
            kw["index"] = index
        else:
            kw["name"] = name or ""
        if model is not None:
            kw["model"] = model
        if x is not None:
            kw["x"] = x
        if y is not None:
            kw["y"] = y
        if z is not None:
            kw["z"] = z
        return self.c.request("start_brain", **kw)

    def active_scripts(self) -> dict:
        return self.c.request("active_scripts")

    def script_goto(self, rel: int, name: str | None = None) -> dict:
        kw = {"rel": rel}
        if name: kw["name"] = name
        return self.c.request("script_goto", **kw)

    def script_patch(self, rel: int, data: bytes, name: str | None = None) -> dict:
        kw = {"rel": rel, "hex": data.hex()}
        if name: kw["name"] = name
        return self.c.request("script_patch", **kw)

    def mission_menu(self, index: int, start_rel: int = 0, patch_rel: int | None = None,
                     text: str | None = None) -> dict:
        kw = {"index": index, "start_rel": start_rel}
        if patch_rel is not None:
            kw["patch_rel"] = patch_rel
        if text:
            kw["text"] = text
        return self.c.request("mission_menu", **kw)

    def script_hold(self) -> dict:
        return self.c.request("script_hold")

    def start_main_script(self, rel: int) -> dict:
        return self.c.request("start_main_script", rel=rel)

    def script_code(self, name: str, offset: int = -2048, length: int = 4096) -> dict:
        return self.c.request("script_code", name=name, offset=offset, len=length)

    def script_local(self, index: int, value: int | None = None, fvalue: float | None = None,
                     name: str | None = None) -> dict:
        kw = {"index": index}
        if value is not None: kw["value"] = value
        if fvalue is not None: kw["fvalue"] = fvalue
        if name: kw["name"] = name
        return self.c.request("script_local", **kw)

    def mission_list(self) -> dict:
        return self.c.request("mission_list")

    def launch_mission(self, index: int) -> dict:
        return self.c.request("launch_mission", index=index)

    def terminate_mission(self) -> dict:
        return self.c.request("terminate_mission")

    def streamed_list(self) -> dict:
        return self.c.request("streamed_list")

    def load_streamed_script(self, name: str | None = None, index: int | None = None) -> dict:
        if index is not None:
            return self.c.request("load_streamed_script", index=index)
        return self.c.request("load_streamed_script", name=name or "")

    def start_streamed_script(self, name: str | None = None, index: int | None = None,
                              locals: list[int | float] | None = None) -> dict:
        kw = {}
        if index is not None: kw["index"] = index
        elif name: kw["name"] = name
        if locals is not None: kw["locals"] = ",".join(str(v) for v in locals)
        return self.c.request("start_streamed_script", **kw)

    def stop_streamed_script(self, name: str | None = None, index: int | None = None) -> dict:
        if index is not None:
            return self.c.request("stop_streamed_script", index=index)
        return self.c.request("stop_streamed_script", name=name or "")

    def cheat(self, slot: int) -> dict:
        return self.c.request("cheat", slot=slot)

    def clothes_state(self) -> dict:
        return self.c.request("clothes_state")

    def clothes(self, texture: str, model: str, type: int = 0) -> dict:
        return self.c.request("clothes", texture=texture, model=model, type=type)

    def load_anim_block(self, block: str) -> dict:
        return self.c.request("load_anim_block", block=block)

    def load_ifp_file(self, path: str, block: str = "") -> dict:
        kw = {"path": str(path)}
        if block:
            kw["block"] = block
        return self.c.request("load_ifp_file", **kw)

    def unload_last_anim_file(self) -> dict:
        return self.c.request("unload_last_anim_file")

    def play_anim(self, handle: int, anim: str, block: str = "ped", delta: float = 4.0,
                  loop: int = 1, time_ms: int = 0) -> dict:
        return self.c.request("play_anim", handle=handle, anim=anim, block=block, delta=delta,
                              loop=loop, time=time_ms)

    def window_pos(self, x: int, y: int, w: int | None = None, h: int | None = None) -> dict:
        kw = {"x": x, "y": y}
        if w is not None:
            kw["w"] = w
        if h is not None:
            kw["h"] = h
        return self.c.request("window_pos", **kw)

    def vehicle_info(self, handle: int) -> dict:
        return self.c.request("vehicle_info", handle=handle)

    def vehicle_physics(self, handle: int, **kw) -> dict:
        return self.c.request("vehicle_physics", handle=handle, **kw)

    def vehicle_teleport(self, handle: int, x: float, y: float, z: float, heading: float | None = None) -> dict:
        kw = {"handle": handle, "x": x, "y": y, "z": z}
        if heading is not None:
            kw["heading"] = heading
        return self.c.request("vehicle_teleport", **kw)

    def vehicle_mod(self, handle: int, model: int) -> dict:
        return self.c.request("vehicle_mod", handle=handle, model=model)

    def vehicle_colour(self, handle: int, c1: int | None = None, c2: int | None = None,
                       c3: int | None = None, c4: int | None = None) -> dict:
        kw = {"handle": handle}
        for key, value in (("c1", c1), ("c2", c2), ("c3", c3), ("c4", c4)):
            if value is not None:
                kw[key] = value
        return self.c.request("vehicle_colour", **kw)

    def vehicle_nitro(self, handle: int) -> dict:
        return self.c.request("vehicle_nitro", handle=handle)

    def vehicle_paintjob(self, handle: int, value: int) -> dict:
        return self.c.request("vehicle_paintjob", handle=handle, value=value)

    def spawn_ped(self, pedtype: int, model: int, x: float, y: float, z: float) -> dict:
        return self.c.request("spawn_ped", pedtype=pedtype, model=model, x=x, y=y, z=z)

    def ped_bone_pos(self, handle: int, bone: int = 5) -> dict:
        return self.c.request("ped_bone_pos", handle=handle, bone=bone)

    def ped_info(self, handle: int) -> dict:
        return self.c.request("ped_info", handle=handle)

    def delete_ped(self, handle: int) -> dict:
        return self.c.request("delete_ped", handle=handle)

    def object_cycle(self, model: int, x: float = 2495.0, y: float = -1670.0, z: float = 14.0) -> dict:
        return self.c.request("object_cycle", model=model, x=x, y=y, z=z)

    def spawn_object(self, model: int, x: float, y: float, z: float) -> dict:
        return self.c.request("spawn_object", model=model, x=x, y=y, z=z)

    def nearby_objects(self, x: float, y: float, z: float, radius: float = 100.0, limit: int = 64, model: int | None = None) -> dict:
        kw = {"x": x, "y": y, "z": z, "radius": radius, "limit": limit}
        if model is not None: kw["model"] = model
        return self.c.request("nearby_objects", **kw)

    def crane_state(self) -> dict:
        return self.c.request("crane_state")

    def object_info(self, handle: int) -> dict:
        return self.c.request("object_info", handle=handle)

    def delete_object(self, handle: int) -> dict:
        return self.c.request("delete_object", handle=handle)

    def spawn_pickup(self, model: int, pickup_type: int, x: float, y: float, z: float) -> dict:
        return self.c.request("spawn_pickup", model=model, type=pickup_type, x=x, y=y, z=z)

    def delete_pickup(self, handle: int) -> dict:
        return self.c.request("delete_pickup", handle=handle)

    def load_model(self, model: int) -> dict:
        return self.c.request("load_model", model=model)


    def new_game(self) -> dict:
        return self.c.request("new_game")

    def skip_prologue(self) -> dict:
        return self.c.request("skip_prologue")

    def wait_freeplay(self, initial_wait: float = 3.2, timeout: float = 20.0) -> dict:
        """Wait for the auto-started intro mission, then clear it and its cutscene state."""
        time.sleep(initial_wait)
        deadline = time.time() + timeout
        last = {}
        while time.time() < deadline:
            last = self.skip_prologue()
            time.sleep(0.25)
            info = self.c.request("streaming_info", model=7)
            if info.get("ok") and info.get("cutsceneProcessing") == 0:
                return {"ok": True, "cleared": last.get("cleared", 0), "cutscene_processing": 0}
        raise TimeoutError(f"cutscene state did not clear: last={last!r}")

    def menu_state(self) -> dict:
        return self.c.request("menu_state")

    def menu_screens(self, text: bool = True) -> dict:
        return self.c.request("menu_screens", text=text)

    def menu_screen_info(self, screen: int) -> dict:
        return self.c.request("menu_screen_info", screen=screen)

    def menu_open(self) -> dict:
        return self.c.request("menu_open")

    def menu_close(self) -> dict:
        return self.c.request("menu_close")

    def menu_show(self, screen: int, option: int = 0) -> dict:
        return self.c.request("menu_show", screen=screen, option=option)

    def menu_screen(self, screen: int, option: int = 0) -> dict:
        return self.c.request("menu_screen", screen=screen, option=option)

    def menu_option(self, option: int) -> dict:
        return self.c.request("menu_option", option=option)

    def menu_input(self, down: int = 0, up: int = 0, enter: int = 0, back: int = 0, leftright: int = 0) -> dict:
        return self.c.request("menu_input", down=down, up=up, enter=enter, back=back, leftright=leftright)

    def menu_set_slot(self, slot: int) -> dict:
        return self.c.request("menu_set_slot", slot=int(slot))

    def menu_text(self, key: str) -> dict:
        return self.c.request("menu_text", key=key)

    def script_menu_clear(self) -> dict:
        return self.c.request("script_menu_clear")

    def script_menu_state(self) -> dict:
        return self.c.request("script_menu_state")

    def script_menu_select(self, item: int, menu_id: int | None = None, accept: bool = False) -> dict:
        kw = {"item": item}
        if menu_id is not None:
            kw["id"] = menu_id
        if accept:
            kw["accept"] = 1
        return self.c.request("script_menu_select", **kw)

    def add_score(self, amount: int, player: int = 0) -> dict:
        return self.script(ScriptBuilder().op(265).i(player).i(amount))

    def garage_list(self) -> dict:
        return self.c.request("garage_list")

    def vision_state(self) -> dict:
        return self.c.request("vision_state")

    def timer_scale(self, set: float | None = None) -> dict:
        kw = {}
        if set is not None: kw["set"] = set
        return self.c.request("timer_scale", **kw)

    def cheat_active(self, slot: int, set: int | None = None) -> dict:
        kw = {"slot": int(slot)}
        if set is not None: kw["set"] = int(set)
        return self.c.request("cheat_active", **kw)

    def radar_state(self) -> dict:
        return self.c.request("radar_state")

    def radio_state(self) -> dict:
        return self.c.request("radio_state")

    def radio_action(self, action: str, **kw) -> dict:
        return self.c.request("radio_action", action=action, **kw)

    def gang_state(self) -> dict:
        return self.c.request("gang_state")

    def gang_action(self, action: str, **kw) -> dict:
        return self.c.request("gang_action", action=action, **kw)

    def radar_spawn_all(self, x: float | None = None, y: float | None = None, z: float | None = None) -> dict:
        kw = {}
        if x is not None: kw["x"] = x
        if y is not None: kw["y"] = y
        if z is not None: kw["z"] = z
        return self.c.request("radar_spawn_all", **kw)

    def radar_legend_all(self) -> dict:
        return self.c.request("radar_legend_all")

    def radar_clear(self) -> dict:
        return self.c.request("radar_clear")

    def body_state(self) -> dict:
        return self.c.request("body_state")

    def body_rebuild(self) -> dict:
        return self.c.request("body_rebuild")

    def stat_get(self, index: int) -> dict:
        return self.c.request("stat_get", index=int(index))

    def stat_set(self, index: int, value: float) -> dict:
        return self.c.request("stat_set", index=int(index), value=float(value))

    def script_global(self, index: int, value: int | None = None, fvalue: float | None = None, text: str | None = None) -> dict:
        kw = {"index": hex(index) if isinstance(index, int) else index}
        if value is not None:
            kw["value"] = value
        if fvalue is not None:
            kw["fvalue"] = fvalue
        if text is not None:
            kw["text"] = text
        return self.c.request("script_global", **kw)

    def anim_active(self, name: str, block: str = "ped") -> dict:
        return self.c.request("anim_active", block=block, name=name)

    def weather_get(self) -> dict:
        return self.c.request("weather_get")

    def fx_spawn(self, name: str, x: float, y: float, z: float) -> dict:
        return self.c.request("fx_spawn", name=name, x=x, y=y, z=z)

    def pickups_list(self, type: int | None = None, limit: int = 200) -> dict:
        kw = {"limit": limit}
        if type is not None:
            kw["type"] = type
        return self.c.request("pickups_list", **kw)

    def tag_state(self) -> dict:
        return self.c.request("tag_state")

    def water_cannon_state(self) -> dict:
        return self.c.request("water_cannon_state")

    def fire_spawn(self, x: float, y: float, z: float, size: float = 0.8) -> dict:
        return self.c.request("fire_spawn", x=x, y=y, z=z, size=size)

    def fire_count(self, x: float, y: float, z: float, radius: float = 5.0) -> dict:
        return self.c.request("fire_count", x=x, y=y, z=z, radius=radius)

    def model_bounds(self, model: int) -> dict:
        return self.c.request("model_bounds", model=model)

    def vehicle_extra(self, handle: int) -> dict:
        return self.c.request("vehicle_extra", handle=handle)

    def vehicle_alarm(self, handle: int, state: int | None = None) -> dict:
        kw = {"handle": handle}
        if state is not None: kw["state"] = state
        return self.c.request("vehicle_alarm", **kw)

    def undisturbed(self, vehicle: int | None = None) -> dict:
        """Harden the player (and optional vehicle) for tests that must not be disturbed.

        Applies all five ped proofs, high health, no drowning, never-tired,
        bulletproof vest, zero/max-zero wanted level, full stamina and, when a
        vehicle handle is passed, all vehicle proofs/no visible damage/no tyre
        burst/upside-down immunity. SA has no hunger meter; high health/proofs
        cover starvation-like damage sources.
        """
        p = self.state().get("player") or {}
        ph = int(p.get("handle", 1))
        b = ScriptBuilder()
        b.op(683).i(ph).i(1).i(1).i(1).i(1).i(1)      # SET_CHAR_PROOFS
        b.op(1240).i(ph).i(0)                          # SET_CHAR_DROWNS_IN_WATER false
        b.op(2363).i(ph).i(1)                          # SET_CHAR_BULLETPROOF_VEST
        b.op(2223).i(ph).i(1000)                       # SET_CHAR_MAX_HEALTH
        b.op(547).i(ph).i(1000)                        # SET_CHAR_HEALTH
        b.op(816).i(0).i(1)                            # SET_PLAYER_NEVER_GETS_TIRED
        b.op(272).i(0)                                 # CLEAR_WANTED_LEVEL
        b.op(496).i(0)                                 # SET_MAX_WANTED_LEVEL 0
        if vehicle is not None:
            vh = int(vehicle)
            b.op(684).i(vh).i(1).i(1).i(1).i(1).i(1)  # SET_CAR_PROOFS
            b.op(1005).i(vh).i(1)                      # SET_UPSIDEDOWN_CAR_NOT_DAMAGED
            b.op(1013).i(vh).i(0)                      # SET_CAR_CAN_BE_DAMAGED false
            b.op(1343).i(vh).i(0)                      # SET_CAN_BURST_CAR_TYRES false
            b.op(2130).i(vh).i(0)                      # SET_CAR_CAN_BE_VISIBLY_DAMAGED false
        r = self.script(b)
        try:
            self.stat_set(22, 1000.0)                  # STAMINA
        except Exception:
            pass
        return {"ok": bool(r.get("ok")), "script": r, "player": ph, "vehicle": vehicle}

    def prostitute_solicit(self, handle: int, dry_run: int | None = None) -> dict:
        kw = {"handle": handle}
        if dry_run is not None: kw["dry_run"] = dry_run
        return self.c.request("prostitute_solicit", **kw)

    def task_info(self, handle: int | None = None) -> dict:
        kw = {}
        if handle is not None: kw["handle"] = handle
        return self.c.request("task_info", **kw)

    def ped_wander(self, handle: int) -> dict:
        return self.c.request("ped_wander", handle=handle)

    def stunt_counter(self, kind: str, value: int = 6000, dist: float | None = None) -> dict:
        kw = {"kind": kind, "value": value}
        if dist is not None: kw["dist"] = dist
        return self.c.request("stunt_counter", **kw)

    def window_rect(self) -> dict:
        return self.c.request("window_rect")

    def melee_state(self) -> dict:
        return self.c.request("melee_state")

    def onscreen_counters(self) -> dict:
        return self.c.request("onscreen_counters")

    def hud_help(self) -> dict:
        return self.c.request("hud_help")

    def hud_text(self) -> dict:
        return self.c.request("hud_text")

    def player_breath(self, set: float | None = None) -> dict:
        kw = {}
        if set is not None: kw["set"] = set
        return self.c.request("player_breath", **kw)

    def clock_get(self) -> dict:
        return self.c.request("clock_get")

    def camera_set(self, mode: int | None = None, front: tuple[float, float, float] | None = None,
                   source: tuple[float, float, float] | None = None) -> dict:
        kw = {}
        if mode is not None:
            kw["mode"] = mode
        if front is not None:
            kw["fx"], kw["fy"], kw["fz"] = front
        if source is not None:
            kw["sx"], kw["sy"], kw["sz"] = source
        return self.c.request("camera_set", **kw)

    def driveby_driver(self, side: str = "left") -> dict:
        return self.c.request("driveby_driver", side=side)

    def driveby_task_fire(self, front: tuple[float, float, float] | None = None) -> dict:
        kw = {}
        if front is not None:
            kw["fx"], kw["fy"], kw["fz"] = front
        return self.c.request("driveby_task_fire", **kw)

    def driveby_task_step(self, front: tuple[float, float, float] | None = None) -> dict:
        kw = {}
        if front is not None:
            kw["fx"], kw["fy"], kw["fz"] = front
        return self.c.request("driveby_task_step", **kw)

    def key_set(self, key: str, value: int = 1) -> dict:
        return self.c.request("key_set", key=key, value=value)

    def key_clear(self) -> dict:
        return self.c.request("key_clear")
    def mouse_set(self, left: int | None = None, right: int | None = None, dx: float | None = None, dy: float | None = None) -> dict:
        kw = {}
        if left is not None: kw["left"] = left
        if right is not None: kw["right"] = right
        if dx is not None: kw["dx"] = dx
        if dy is not None: kw["dy"] = dy
        return self.c.request("mouse_set", **kw)

    def camera_dir(self) -> dict:
        return self.c.request("camera_dir")

    def script_ptr_info(self, ptr) -> dict:
        return self.c.request("script_ptr_info", ptr=hex(int(ptr, 16)) if isinstance(ptr, str) else hex(int(ptr)))

    def script_goto_ptr(self, ptr, rel: int) -> dict:
        return self.c.request("script_goto_ptr", ptr=hex(int(ptr, 16)) if isinstance(ptr, str) else hex(int(ptr)), rel=int(rel))

    def script_call_ptr(self, ptr, rel: int, return_rel: int) -> dict:
        return self.c.request("script_call_ptr", ptr=hex(int(ptr, 16)) if isinstance(ptr, str) else hex(int(ptr)), rel=int(rel), return_rel=int(return_rel))

    def streamed_info(self, name: str | None = None, index: int | None = None) -> dict:
        kw = {}
        if name is not None: kw["name"] = name
        if index is not None: kw["index"] = index
        return self.c.request("streamed_info", **kw)

    def mouse_clear(self) -> dict:
        return self.c.request("mouse_clear")

    def pad_macro(self, mode: str = "stop", interval: int = 45, duration: int = 15000) -> dict:
        return self.c.request("pad_macro", mode=mode, interval=int(interval), duration=int(duration))

    def pad_state(self) -> dict:
        return self.c.request("pad_state")

    def pad_set(self, **fields) -> dict:
        return self.c.request("pad_set", **fields)

    def pad_clear(self) -> dict:
        return self.c.request("pad_clear")

    def entry_exits(self, limit: int = 0) -> dict:
        return self.c.request("entry_exits", limit=limit)

    def interior_markers(self, limit: int = 32, scope: str = "exterior", index: int | None = None,
                         where: str | None = None) -> dict:
        kw = {"limit": limit, "scope": scope}
        if index is not None:
            kw["index"] = index
        if where is not None:
            kw["where"] = where
        return self.c.request("interior_markers", **kw)

    def enter_interior(self, index: int | None = None, title: str | None = None) -> dict:
        if index is not None:
            return self.c.request("enter_interior", index=index)
        return self.c.request("enter_interior", title=title or "")

    def clear_markers(self) -> dict:
        return self.c.request("clear_markers")


def connect(port: int = DEFAULT_PORT, timeout: float = 20.0) -> Tool:
    return Tool(Client(port=port, timeout=timeout))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_launch = sub.add_parser("launch", help="launch pure gta_sa.exe and inject the toolkit")
    p_launch.add_argument("--game-dir", default=str(DEFAULT_GAME))
    p_launch.add_argument("--dll", default=str(DEFAULT_DLL))
    p_launch.add_argument("--timeout", type=float, default=60.0)
    p_cmd = sub.add_parser("cmd", help="send a protocol command line")
    p_cmd.add_argument("line", nargs=argparse.REMAINDER)
    p_state = sub.add_parser("state", help="print game state")
    p_info = sub.add_parser("info", help="print toolkit info")
    p_stop = sub.add_parser("stop", help="terminate the launcher-started pid")
    p_stop.add_argument("pid", type=int)
    args = ap.parse_args()
    try:
        if args.cmd == "launch":
            pid, port = launch(Path(args.game_dir), Path(args.dll), args.port, args.timeout)
            print(json.dumps({"ok": True, "pid": pid, "port": port}))
            return 0
        if args.cmd == "stop":
            terminate_pid(args.pid)
            print(json.dumps({"ok": True, "pid": args.pid}))
            return 0
        c = Client(port=args.port)
        try:
            if args.cmd == "cmd":
                print(json.dumps(c.request_line(" ".join(args.line))))
            elif args.cmd == "state":
                print(json.dumps(c.state(), indent=2))
            elif args.cmd == "info":
                print(json.dumps(c.info(), indent=2))
        finally:
            c.close()
        return 0
    except Exception as e:
        print(json.dumps({"ok": False, "error": repr(e)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
