"""Battery: charge, health, power draw. Windows reports all of it, nothing has to be installed."""

import ctypes
import logging
import struct
from dataclasses import dataclass

log = logging.getLogger("vitalium.battery")
UNKNOWN = 0xFFFFFFFF
UNKNOWN_RATE = -0x80000000
ONLINE, DISCHARGING, CHARGING = 1, 2, 4
RELATIVE = 0x40000000  # the battery counts in its own units, not in mWh
GUID = struct.pack("<IHH8B", 0x72631E54, 0x78A4, 0x11D0, 0xBC, 0xF7, 0x00, 0xAA, 0x00, 0xB7, 0xB3, 0x2A)


@dataclass
class Pack:
    """One battery. Energy in mWh, rate in mW (negative while it empties), None when the battery does not say."""

    state: int
    designed: int | None
    full: int | None
    now: int | None
    rate: int | None
    cycles: int


def decode(info: bytes, status: bytes) -> Pack:
    """BATTERY_INFORMATION and BATTERY_STATUS as Windows fills them in."""
    capabilities, designed, full, cycles = (struct.unpack_from("<I", info, at)[0] for at in (0, 12, 16, 32))
    state, now, _voltage, rate = struct.unpack("<IIIi", status)
    real = not capabilities & RELATIVE
    known = lambda value: value if value not in (0, UNKNOWN) else None
    return Pack(state, known(designed) if real else None, known(full), now if now != UNKNOWN else None,
                rate if real and rate != UNKNOWN_RATE else None, cycles if cycles != UNKNOWN else 0)


def summary(packs: list[Pack], percent: int, plugged: bool, seconds_left: int | None) -> dict:
    """What the interface shows. `percent`, `plugged` and `seconds_left` come from Windows itself."""
    charging = any(p.state & CHARGING for p in packs)
    emptying = any(p.state & DISCHARGING for p in packs) or not plugged
    designed, full = [p.designed for p in packs], [p.full for p in packs]
    health = None
    if packs and all(designed) and all(full):
        # A new battery often holds a little more than it was designed for
        health = min(100, round(sum(full) / sum(designed) * 100))
    rates = [p.rate for p in packs if p.rate]
    watts = abs(sum(rates)) / 1000 if rates else None
    seconds = None
    if packs and watts and all(full) and all(p.now is not None for p in packs):
        now = sum(p.now for p in packs)
        if charging:
            seconds = max(0, sum(full) - now) / (watts * 1000) * 3600
        elif emptying:
            seconds = now / (watts * 1000) * 3600
    if emptying and not charging and seconds_left:
        seconds = seconds_left  # Windows smooths its own estimate
    if seconds is not None and not 60 <= seconds < 48 * 3600:
        seconds = None
    state = "charging" if charging else "on_battery" if emptying else "full" if percent >= 98 else "plugged"
    return {"percent": percent, "state": state, "plugged": plugged, "watts": watts if state in ("charging", "on_battery") else None,
            "minutes": round(seconds / 60) if seconds and state in ("charging", "on_battery") else None, "health": health,
            "cycles": max((p.cycles for p in packs), default=0),
            "full": sum(full) / 1000 if health is not None else None, "designed": sum(designed) / 1000 if health is not None else None}


class Battery:
    """Windows only. `read()` is None on a computer without a battery."""

    def __init__(self) -> None:
        from ctypes import wintypes as w

        self._w = w
        k, s = self._k, self._s = ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("setupapi", use_last_error=True)
        k.CreateFileW.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
        k.CreateFileW.restype = w.HANDLE
        k.CloseHandle.argtypes = [w.HANDLE]
        k.DeviceIoControl.argtypes = [w.HANDLE, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
        s.SetupDiGetClassDevsW.argtypes, s.SetupDiGetClassDevsW.restype = [ctypes.c_void_p, w.LPCWSTR, w.HWND, w.DWORD], w.HANDLE
        s.SetupDiEnumDeviceInterfaces.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
        s.SetupDiGetDeviceInterfaceDetailW.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.POINTER(w.DWORD), ctypes.c_void_p]
        s.SetupDiDestroyDeviceInfoList.argtypes = [w.HANDLE]
        self._paths: list[str] | None = None

    def power(self) -> tuple[int, bool, int | None] | None:
        """(percent, plugged in, seconds left). None without a battery."""
        data = ctypes.create_string_buffer(12)
        if not self._k.GetSystemPowerStatus(data):
            return None
        line, flag, percent, _saver, left, _full = struct.unpack("<BBBBII", data.raw)
        if flag == 255 or flag & 128 or percent > 100:
            return None
        return percent, line == 1, left if left != UNKNOWN else None

    def read(self) -> dict | None:
        power = self.power()
        if power is None:
            return None
        if self._paths is None:
            self._paths = self._find()
        packs = [pack for path in self._paths if (pack := self._ask(path))]
        return summary(packs, *power)

    def _find(self) -> list[str]:
        s, w, found = self._s, self._w, []
        devices = s.SetupDiGetClassDevsW(GUID, None, None, 0x12)  # present, with an interface
        if devices in (None, ctypes.c_void_p(-1).value):
            return []
        try:
            for index in range(8):
                interface = ctypes.create_string_buffer(struct.pack("<I", 32) + bytes(28), 32)  # 64-bit SP_DEVICE_INTERFACE_DATA
                if not s.SetupDiEnumDeviceInterfaces(devices, None, GUID, index, interface):
                    break
                size = w.DWORD()
                s.SetupDiGetDeviceInterfaceDetailW(devices, interface, None, 0, ctypes.byref(size), None)
                if not 8 <= size.value < 4096:
                    continue
                detail = ctypes.create_string_buffer(size.value + 2)
                struct.pack_into("<I", detail, 0, 8)  # 64-bit cbSize of the fixed part
                if s.SetupDiGetDeviceInterfaceDetailW(devices, interface, detail, size, None, None):
                    found.append(detail.raw[4:].decode("utf-16-le", "ignore").split("\0")[0])
        finally:
            s.SetupDiDestroyDeviceInfoList(devices)
        return found

    def _control(self, handle, code: int, question: bytes, size: int) -> bytes | None:
        answer, got = ctypes.create_string_buffer(size), self._w.DWORD()
        done = self._k.DeviceIoControl(handle, code, question, len(question), answer, size, ctypes.byref(got), None)
        return answer.raw if done and got.value >= size else None

    def _ask(self, path: str) -> Pack | None:
        handle = self._k.CreateFileW(path, 0xC0000000, 3, None, 3, 0x80, None)
        if handle in (None, ctypes.c_void_p(-1).value):
            return None
        try:
            tag = self._control(handle, 0x294040, struct.pack("<I", 0), 4)
            if not tag or tag == bytes(4):
                return None
            info = self._control(handle, 0x294044, tag + struct.pack("<ii", 0, 0), 36)
            status = self._control(handle, 0x29404C, tag + struct.pack("<IIII", 0, 0, 0, 0), 16)
            return decode(info, status) if info and status else None
        finally:
            self._k.CloseHandle(handle)
