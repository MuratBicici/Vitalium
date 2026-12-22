"""Reads the graphics card in a process of its own, and answers the measuring thread over a pipe.

An NVIDIA card is asked through its driver's own library. Every other card (AMD, Intel) is read from what Windows keeps about it, the numbers
Task Manager shows: load, memory and, when the driver tells it, the heat. Windows knows no watts.

Inside the window's process nvml.dll held up drawing: closing the window waited up to two seconds for it.
Only the standard library is used here, so this file runs as it is (python -I gpureader.py) or from the packed program
(see iumkit.launch). It stops when told to or when its input ends, which is also when the program that started it ends.

Asked "read", it answers one line of JSON. The first line it writes is {"name": ...} or {"error": ...}.
"""

import ctypes
import json
import sys
from ctypes import wintypes as w

DRAWS, SOFTWARE, DISCRETE = 1, 4, 16  # bits of D3DKMT_ADAPTERTYPE
OWN_MEMORY = 2**30          # a card with less memory of its own than this works in the computer's memory


class Nvidia:
    """nvml.dll comes with the driver."""

    def __init__(self) -> None:
        d = self._d = ctypes.WinDLL("nvml.dll")
        P, U = ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint)
        for name, takes in (("Init_v2", []), ("Shutdown", []), ("DeviceGetHandleByIndex_v2", [ctypes.c_uint, ctypes.POINTER(P)]), ("DeviceGetName", [P, P, ctypes.c_uint]),
                            ("DeviceGetUtilizationRates", [P, U]), ("DeviceGetMemoryInfo", [P, P]), ("DeviceGetTemperature", [P, ctypes.c_int, U]), ("DeviceGetPowerUsage", [P, U])):
            function = getattr(d, "nvml" + name)
            function.argtypes, function.restype = takes, ctypes.c_int
        if d.nvmlInit_v2():
            raise OSError("nvml did not start")
        self._h, text = P(), ctypes.create_string_buffer(96)
        if d.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self._h)):
            d.nvmlShutdown()
            raise OSError("no graphics card")
        d.nvmlDeviceGetName(self._h, text, 96)
        self.name = text.value.decode(errors="replace").replace("NVIDIA ", "").replace("GeForce ", "")

    def read(self) -> dict:
        load, memory, heat, power = (ctypes.c_uint * 2)(), (ctypes.c_ulonglong * 3)(), ctypes.c_uint(), ctypes.c_uint()
        d, h = self._d, self._h
        no_load, no_memory = d.nvmlDeviceGetUtilizationRates(h, load), d.nvmlDeviceGetMemoryInfo(h, memory)
        no_heat, no_power = d.nvmlDeviceGetTemperature(h, 0, ctypes.byref(heat)), d.nvmlDeviceGetPowerUsage(h, ctypes.byref(power))
        return {"name": self.name, "load": 0 if no_load else load[0], "used": 0 if no_memory else memory[2], "total": 0 if no_memory else memory[0],
                "heat": None if no_heat else heat.value, "watts": None if no_power else power.value / 1000}

    def close(self) -> None:
        self._d.nvmlShutdown()


def cards() -> list[dict]:
    """Every graphics card Windows knows, asked from its kernel: no driver library is loaded and no card is woken."""
    if sys.platform != "win32":
        return []

    class Adapter(ctypes.Structure):
        _fields_ = (("handle", w.UINT), ("low", w.DWORD), ("high", w.LONG), ("sources", w.ULONG), ("moves", w.BOOL))

    class Adapters(ctypes.Structure):
        _fields_ = (("count", w.ULONG), ("list", ctypes.POINTER(Adapter)))

    gdi = ctypes.WinDLL("gdi32")
    found = Adapters(0, None)
    if gdi.D3DKMTEnumAdapters2(ctypes.byref(found)) or not found.count:
        return []
    room = (Adapter * found.count)()
    found.list = room
    if gdi.D3DKMTEnumAdapters2(ctypes.byref(found)):
        return []
    out = []
    for adapter in room[: found.count]:
        kind, sizes, names = w.UINT(), (ctypes.c_ulonglong * 3)(), (w.WCHAR * (260 * 4))()
        if not _ask(gdi, adapter.handle, 15, kind) and kind.value & (DRAWS | SOFTWARE) == DRAWS and not _ask(gdi, adapter.handle, 3, sizes):  # a virtual computer's screen may only show
            _ask(gdi, adapter.handle, 8, names)
            out.append({"handle": adapter.handle, "luid": f"luid_0x{adapter.high & 0xFFFFFFFF:08X}_0x{adapter.low:08X}", "name": short(names[:260].split("\0")[0]),
                        "discrete": bool(kind.value & DISCRETE) or sizes[0] >= OWN_MEMORY, "own": sizes[0], "shared": sizes[2]})
        else:
            _let_go(gdi, adapter.handle)
    return out


def _ask(gdi, handle: int, kind: int, answer) -> int:
    class Query(ctypes.Structure):  # D3DKMT_QUERYADAPTERINFO
        _fields_ = (("handle", w.UINT), ("kind", ctypes.c_int), ("data", ctypes.c_void_p), ("size", w.UINT))

    return gdi.D3DKMTQueryAdapterInfo(ctypes.byref(Query(handle, kind, ctypes.addressof(answer), ctypes.sizeof(answer))))


def _let_go(gdi, handle: int) -> None:
    gdi.D3DKMTCloseAdapter(ctypes.byref(w.UINT(handle)))


def short(name: str) -> str:
    for part in ("(R)", "(TM)", "(tm)", "AMD ", "NVIDIA ", "GeForce "):
        name = name.replace(part, "")
    return " ".join(name.split())


def counted(found: list[dict], rows: list[tuple[str, float]]) -> list[dict]:
    """Only the cards Windows keeps numbers about. Asking for any other one would fail every time."""
    names = [name.lower() for name, _value in rows]
    return [card for card in found if card["name"] and any(card["luid"].lower() in name for name in names)]


def choose(found: list[dict]) -> dict | None:
    """The card that matters when there are several: one of its own chips before the processor's, then the one with the most memory."""
    return max(found, key=lambda c: (c["discrete"], c["own"]), default=None)


def can_sleep() -> bool:
    """A graphics card beside the processor's can be off on battery, and reading would wake it. The processor's own is always on."""
    try:
        found = cards()
        for card in found:
            _let_go(ctypes.WinDLL("gdi32"), card["handle"])
        return any(card["discrete"] for card in found) or not found
    except (OSError, AttributeError):
        return True


def busiest(rows: list[tuple[str, float]], luid: str) -> float:
    """The load as Task Manager counts it: what every program asks of one engine together, and of the engines the busiest."""
    engines: dict[str, float] = {}
    for name, value in rows:
        if luid.lower() in name.lower():
            engine = name.rpartition("_eng_")[2]
            engines[engine] = engines.get(engine, 0) + value
    return min(100.0, max(engines.values(), default=0.0))


class AnyCard:
    """A card of any maker: Windows' performance counters, and the kernel for the heat."""

    class Heat(ctypes.Structure):  # D3DKMT_ADAPTER_PERFDATA
        _fields_ = (("index", ctypes.c_uint32), ("speeds", ctypes.c_ulonglong * 5), ("fan", w.ULONG), ("power", w.ULONG), ("tenths", w.ULONG), ("state", ctypes.c_ubyte))

    class Row(ctypes.Structure):  # PDH_FMT_COUNTERVALUE_ITEM_W with a double
        _fields_ = (("name", w.LPWSTR), ("status", w.DWORD), ("value", ctypes.c_double))

    def __init__(self) -> None:
        self._gdi, self._pdh = ctypes.WinDLL("gdi32"), ctypes.WinDLL("pdh")
        P, D = ctypes.c_void_p, ctypes.POINTER(w.DWORD)
        for name, takes in (("OpenQueryW", [w.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(P)]), ("AddEnglishCounterW", [P, w.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(P)]),
                            ("CollectQueryData", [P]), ("GetFormattedCounterArrayW", [P, w.DWORD, D, D, P]), ("CloseQuery", [P])):
            function = getattr(self._pdh, "Pdh" + name)
            function.argtypes, function.restype = takes, w.DWORD
        self._query = P()
        if self._pdh.PdhOpenQueryW(None, 0, ctypes.byref(self._query)):
            raise OSError("Windows' counters did not open")
        dedicated, shared = self._count(r"\GPU Adapter Memory(*)\Dedicated Usage"), self._count(r"\GPU Adapter Memory(*)\Shared Usage")
        self._load = self._count(r"\GPU Engine(*)\Utilization Percentage")
        self._pdh.PdhCollectQueryData(self._query)  # a load is the difference between two looks
        found = cards()
        self._card = choose(counted(found, self._rows(dedicated)))
        for card in found:
            if card is not self._card:
                _let_go(self._gdi, card["handle"])
        if self._card is None:
            self._pdh.PdhCloseQuery(self._query)
            raise OSError("no graphics card that Windows counts")
        self.name = self._card["name"]
        self._own = self._card["own"] >= OWN_MEMORY
        self._memory = dedicated if self._own else shared

    def _count(self, path: str):
        counter = ctypes.c_void_p()
        if self._pdh.PdhAddEnglishCounterW(self._query, path, 0, ctypes.byref(counter)):
            self._pdh.PdhCloseQuery(self._query)
            raise OSError("Windows does not count this graphics card")  # before Windows 10 1709, or an old driver
        return counter

    def _rows(self, counter) -> list[tuple[str, float]]:
        as_double, size, count = 0x200 | 0x8000, w.DWORD(0), w.DWORD(0)  # not capped at 100: that is done after adding up
        self._pdh.PdhGetFormattedCounterArrayW(counter, as_double, ctypes.byref(size), ctypes.byref(count), None)
        if not size.value:
            return []
        room = ctypes.create_string_buffer(size.value)
        if self._pdh.PdhGetFormattedCounterArrayW(counter, as_double, ctypes.byref(size), ctypes.byref(count), room):
            return []
        return [(row.name, row.value) for row in ctypes.cast(room, ctypes.POINTER(self.Row))[: count.value] if row.status in (0, 1)]

    def read(self) -> dict:
        self._pdh.PdhCollectQueryData(self._query)
        memory = [value for name, value in self._rows(self._memory) if self._card["luid"].lower() in name.lower()]
        if not memory:
            raise OSError("the graphics card has gone")  # its driver was started again: whoever asks starts this reader again
        heat = self.Heat()
        told = not _ask(self._gdi, self._card["handle"], 62, heat) and heat.tenths
        return {"name": self.name, "load": round(busiest(self._rows(self._load), self._card["luid"])), "used": sum(memory),
                "total": self._card["own" if self._own else "shared"], "heat": round(heat.tenths / 10) if told else None, "watts": None}

    def close(self) -> None:
        self._pdh.PdhCloseQuery(self._query)
        _let_go(self._gdi, self._card["handle"])


def find():
    """NVIDIA's own library tells more (watts), so it goes first."""
    try:
        return Nvidia()
    except (OSError, AttributeError):
        return AnyCard()


def main() -> None:
    try:
        card = find()
    except (OSError, AttributeError) as error:
        print(json.dumps({"error": f"{type(error).__name__}: {error}"}), flush=True)
        return
    try:
        print(json.dumps({"name": card.name}), flush=True)
        for line in sys.stdin:
            if line.strip() != "read":
                break
            print(json.dumps(card.read()), flush=True)
    except OSError:  # the other side went away
        pass
    finally:
        card.close()


if __name__ == "__main__":
    main()
