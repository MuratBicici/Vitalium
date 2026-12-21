"""Running apps: reading the list, grouping it by program, closing a program."""

import ctypes
import os
import struct
import subprocess
import sys
import time

WINDOWS = sys.platform == "win32"
KEEP = {"explorer.exe", "securityhealthsystray.exe"}
SHARED_HOSTS = ("svchost.exe", "services.exe", "lsass.exe", "wininit.exe", "explorer.exe")
_names: dict[str, str] = {}


def decode(data: bytes, base: int) -> list[tuple]:
    """Answer of NtQuerySystemInformation(5) -> [(pid, started, name, processor time, memory)]. base: where the data was in memory."""
    found, at = [], 0
    while at + 88 <= len(data):
        step, _, memory = struct.unpack_from("<IIq", data, at)
        started, user, kernel = struct.unpack_from("<qqq", data, at + 32)
        length, _, _, address = struct.unpack_from("<HHIQ", data, at + 56)
        pid, = struct.unpack_from("<Q", data, at + 80)
        text = address - base
        name = data[text:text + length].decode("utf-16-le", "replace") if length and 0 <= text <= len(data) - length else ""
        if pid:  # 0 is the idle process
            found.append((pid, started, name or "System", user + kernel, memory))
        if not step:
            break
        at += step
    return found


def group(now: list[tuple], before: dict, seconds: float, cores: int, path) -> dict[str, dict]:
    """Adds the processes up per program. before: {(pid, started): processor time}, path: (pid, started) -> exe."""
    groups: dict[str, dict] = {}
    for pid, started, name, spent, memory in now:
        exe = path(pid, started)
        key = (exe or name).lower()
        g = groups.setdefault(key, {"id": key, "exe": exe, "raw": name, "pids": [], "cpu": 0.0, "ram": 0})
        g["pids"].append(pid)
        g["ram"] += memory
        old = before.get((pid, started))
        if old is not None and seconds > 0:
            g["cpu"] += max(0, spent - old) / 1e7 / seconds / cores * 100
    return groups


def closable(exe: str, pids: list[int]) -> bool:
    """Parts of Windows and this program itself are shown but cannot be closed."""
    path = exe.lower().replace("/", "\\")
    root = os.environ.get("SystemRoot", r"C:\Windows").lower().rstrip("\\") + "\\"
    return bool(path) and not path.startswith(root) and "\\windows defender" not in path and path.rsplit("\\", 1)[-1] not in KEEP and os.getpid() not in pids


def program_name(exe: str) -> str:
    """The description of the file ('Steam'), otherwise its name."""
    if exe not in _names:
        name = ""
        if WINDOWS and exe:
            v = ctypes.WinDLL("version")
            size = v.GetFileVersionInfoSizeW(exe, None)
            data = ctypes.create_string_buffer(size or 1)
            at, length = ctypes.c_void_p(), ctypes.c_uint()
            if size and v.GetFileVersionInfoW(exe, 0, size, data) and v.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(at), ctypes.byref(length)) and length.value >= 4:
                language, page = ctypes.cast(at, ctypes.POINTER(ctypes.c_uint16))[0:2]
                if v.VerQueryValueW(data, f"\\StringFileInfo\\{language:04x}{page:04x}\\FileDescription", ctypes.byref(at), ctypes.byref(length)) and length.value:
                    name = ctypes.wstring_at(at, length.value).split("\0")[0].strip()
        stem = exe.replace("\\", "/").rsplit("/", 1)[-1]
        stem = stem[:-4] if stem.lower().endswith(".exe") else stem
        _names[exe] = name or stem[:1].upper() + stem[1:] or "?"
    return _names[exe]


def service_of(pid: int, processes: dict, services: dict) -> str:
    """The Windows service that started a process. processes: {pid: (parent, name)}, services: {pid: [service names]}.

    Shared hosts such as svchost do not count: stopping them would stop other services too.
    """
    for _ in range(3):
        if pid not in processes:
            return ""
        parent, name = processes[pid]
        if name.lower() in SHARED_HOSTS:
            return ""
        if len(services.get(pid, [])) == 1 and '"' not in services[pid][0]:
            return services[pid][0]
        pid = parent
    return ""


class Processes:
    """The Windows side."""

    def __init__(self) -> None:
        from ctypes import wintypes as w

        self._w = w
        self._nt, k = ctypes.WinDLL("ntdll"), ctypes.WinDLL("kernel32")
        self._k = k
        self._nt.NtQuerySystemInformation.argtypes = [ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.POINTER(w.ULONG)]
        self._nt.NtQuerySystemInformation.restype = ctypes.c_ulong
        k.OpenProcess.argtypes, k.OpenProcess.restype = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE
        k.CloseHandle.argtypes = [w.HANDLE]
        k.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
        k.WaitForSingleObject.argtypes, k.WaitForSingleObject.restype = [w.HANDLE, w.DWORD], w.DWORD
        k.TerminateProcess.argtypes = [w.HANDLE, w.UINT]
        self._buffer = ctypes.create_string_buffer(1 << 20)
        self._paths: dict = {}

    def read(self) -> list[tuple]:
        for _ in range(4):
            size = self._w.ULONG()
            code = self._nt.NtQuerySystemInformation(5, self._buffer, len(self._buffer), ctypes.byref(size))
            if code == 0xC0000004:  # the buffer is too small
                self._buffer = ctypes.create_string_buffer(size.value + (1 << 17))
                continue
            if code:
                raise OSError(f"no process list: {code:#x}")
            return decode(ctypes.string_at(self._buffer, size.value), ctypes.addressof(self._buffer))
        raise OSError("the process list does not fit")

    def path(self, pid: int, started: int) -> str:
        key = (pid, started)
        if key not in self._paths:
            if len(self._paths) > 4000:
                self._paths.clear()
            path = ""
            if handle := self._k.OpenProcess(0x1000, False, pid):
                text, size = ctypes.create_unicode_buffer(1024), self._w.DWORD(1024)
                if self._k.QueryFullProcessImageNameW(handle, 0, text, ctypes.byref(size)):
                    path = text.value
                self._k.CloseHandle(handle)
            self._paths[key] = path if ":" in path else ""
        return self._paths[key]

    def _has_window(self, pids: set) -> bool:
        w, u, found = self._w, ctypes.WinDLL("user32"), []
        Callback = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u.EnumWindows.argtypes = [Callback, w.LPARAM]
        u.IsWindowVisible.argtypes = u.GetWindowTextLengthW.argtypes = [w.HWND]
        u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]

        def look(window, _):
            pid = w.DWORD()
            u.GetWindowThreadProcessId(window, ctypes.byref(pid))
            if pid.value in pids and u.IsWindowVisible(window) and u.GetWindowTextLengthW(window):
                found.append(window)
                return False
            return True

        u.EnumWindows(Callback(look), 0)
        return bool(found)

    def close(self, pids: list[int], force: bool) -> str:
        """'' when it is gone, otherwise the key of the reason. 'asking': it may want to save something first."""
        k, handles, refused = self._k, {}, []
        try:
            for pid in pids:
                if handle := k.OpenProcess(0x00100001, False, pid):  # wait and terminate
                    handles[pid] = handle
                elif handle := k.OpenProcess(0x00100000, False, pid):
                    k.CloseHandle(handle)
                    refused.append(pid)
            if refused:
                return self._as_admin(refused)

            def left() -> list[int]:
                return [pid for pid, handle in handles.items() if k.WaitForSingleObject(handle, 0) != 0]

            if not force:
                for i in range(0, len(pids), 60):
                    subprocess.run(["taskkill", *(x for p in pids[i:i + 60] for x in ("/PID", str(p)))], check=False, creationflags=0x08000000, capture_output=True, timeout=10)
                end = time.monotonic() + 3
                while left() and time.monotonic() < end:
                    time.sleep(0.15)
                if left() and self._has_window(set(left())):
                    return "asking"
            for pid in left():
                k.TerminateProcess(handles[pid], 0)
            end = time.monotonic() + 2
            while left() and time.monotonic() < end:
                time.sleep(0.1)
            return "not_closed" if left() else ""
        finally:
            for handle in handles.values():
                k.CloseHandle(handle)

    def _as_admin(self, pids: list[int]) -> str:
        """A program with administrator rights or a service: Windows asks for permission."""
        w = self._w
        service = service_of(pids[0], self._snapshot(), self._services())
        program, arguments = ("sc.exe", f'stop "{service}"') if service else ("taskkill.exe", "/F " + " ".join(f"/PID {p}" for p in pids[:60]))
        execute = ctypes.WinDLL("shell32").ShellExecuteW
        execute.argtypes, execute.restype = [w.HWND, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_int], ctypes.c_ssize_t
        if execute(None, "runas", program, arguments, None, 0) <= 32:
            return "refused"
        end = time.monotonic() + 6
        while time.monotonic() < end:
            time.sleep(0.3)
            alive = self._snapshot()
            if not any(p in alive for p in pids):
                return ""
        return "not_closed"

    def _snapshot(self) -> dict:
        w = self._w

        class Entry(ctypes.Structure):
            _fields_ = [("size", w.DWORD), ("a", w.DWORD), ("pid", w.DWORD), ("b", ctypes.c_size_t), ("c", w.DWORD), ("d", w.DWORD),
                        ("parent", w.DWORD), ("e", ctypes.c_long), ("f", w.DWORD), ("name", w.WCHAR * 260)]

        k = ctypes.WinDLL("kernel32")
        k.CreateToolhelp32Snapshot.restype = w.HANDLE
        handle = w.HANDLE(k.CreateToolhelp32Snapshot(2, 0))
        entry, found = Entry(size=ctypes.sizeof(Entry)), {}
        more = k.Process32FirstW(handle, ctypes.byref(entry))
        while more:
            found[entry.pid] = (entry.parent, entry.name)
            more = k.Process32NextW(handle, ctypes.byref(entry))
        k.CloseHandle(handle)
        return found

    def _services(self) -> dict:
        w = self._w

        class Service(ctypes.Structure):
            _fields_ = [("name", w.LPWSTR), ("title", w.LPWSTR), ("d", w.DWORD * 7), ("pid", w.DWORD), ("flags", w.DWORD)]

        a = ctypes.WinDLL("advapi32")
        a.OpenSCManagerW.argtypes, a.OpenSCManagerW.restype = [w.LPCWSTR, w.LPCWSTR, w.DWORD], w.HANDLE
        a.CloseServiceHandle.argtypes = [w.HANDLE]
        a.EnumServicesStatusExW.argtypes = [w.HANDLE, ctypes.c_int, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD] + [ctypes.POINTER(w.DWORD)] * 3 + [w.LPCWSTR]
        manager = a.OpenSCManagerW(None, None, 4)
        if not manager:
            return {}
        try:
            size, count, resume = w.DWORD(), w.DWORD(), w.DWORD()
            a.EnumServicesStatusExW(manager, 0, 0x30, 1, None, 0, ctypes.byref(size), ctypes.byref(count), ctypes.byref(resume), None)
            data = ctypes.create_string_buffer(size.value + 8192)
            resume.value = 0
            if not a.EnumServicesStatusExW(manager, 0, 0x30, 1, data, len(data), ctypes.byref(size), ctypes.byref(count), ctypes.byref(resume), None):
                return {}
            found: dict = {}
            for service in (Service * count.value).from_buffer(data):
                found.setdefault(service.pid, []).append(service.name)
            return found
        finally:
            a.CloseServiceHandle(manager)
