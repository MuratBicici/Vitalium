"""Reads the NVIDIA graphics card in a process of its own, and answers the measuring thread over a pipe.

Inside the window's process nvml.dll held up drawing: closing the window waited up to two seconds for it.
Only the standard library is used here, so this file runs as it is (python -I gpureader.py) or from the packed program
(vitalium.exe --gpu-reader). It stops when told to or when its input ends, which is also when the program that started it ends.

Asked "read", it answers one line of JSON. The first line it writes is {"name": ...} or {"error": ...}.
"""

import ctypes
import json
import sys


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


def main() -> None:
    try:
        card = Nvidia()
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
