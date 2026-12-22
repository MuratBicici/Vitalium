"""Made-up numbers, to try the interface where there is no Windows."""

import math
import time

from .battery import CHARGING, DISCHARGING, ONLINE, Pack, summary


class Demo:
    cores = 24

    def __init__(self) -> None:
        self.turn, self.log, self.plugged, self.has_battery = 0, [], False, True
        self.processes = self
        self.programs = {r"C:\p\chrome.exe": [14, 3.1, 4200], r"C:\p\javaw.exe": [1, 18.4, 7900], r"C:\p\Discord.exe": [6, 1.2, 640], r"C:\p\Spotify.exe": [5, 0.6, 380],
                         r"C:\p\Code.exe": [11, 2.2, 1900], r"C:\Windows\System32\svchost.exe": [80, 0.8, 900], r"C:\Windows\explorer.exe": [1, 0.2, 260], r"C:\p\steam.exe": [3, 0.1, 210]}
        self._spent: dict[int, float] = {}
        self._paths: dict[int, str] = {}

    def start(self): self.log.append("start")
    def stop(self): self.log.append("stop")

    def cpu(self):
        self.turn += 1
        return [max(1, min(100, 30 + 28 * math.sin(self.turn * 0.5 + i * 1.7) + 20 * math.sin(i * 2.3))) for i in range(24)]

    def ram(self): return (14.3 + (self.turn % 7) * 0.3) * 2**30, 31.4 * 2**30

    gpu_name = "RTX 5070 Ti Laptop GPU"

    def gpu_waits(self): return False

    def gpu_can_sleep(self): return True

    def gpu_ready(self): return True

    def gpu(self):
        self.log.append("gpu")
        return {"name": "RTX 5070 Ti Laptop GPU", "load": (self.turn * 13) % 90, "used": 5.2 * 2**30, "total": 12 * 2**30, "heat": 58, "watts": 41.6}

    def disks(self): return [("C:", 612 * 2**30, 952 * 2**30), ("D:", 1.5 * 2**40, 1.8 * 2**40)]
    def disk_bytes(self): return self.turn * 24 * 2**20, self.turn * 3 * 2**20
    def net_bytes(self): return {"Wi-Fi": (int(self.turn * (4 + self.turn % 5) * 2**20), self.turn * 300 * 2**10), "vEthernet": (5, 5)}
    def started(self): return time.time() - 5 * 3600 - 720

    def battery(self):
        if not self.has_battery:
            return None
        rate = 61000 if self.plugged else -int(21400 + 4000 * math.sin(self.turn))
        return summary([Pack(ONLINE | CHARGING if self.plugged else DISCHARGING, 90000, 82800, 60400, rate, 214)], 73, self.plugged, None)

    def read(self):
        found, pid = [], 10
        for exe, (count, cpu, memory) in self.programs.items():
            for _ in range(count):
                pid += 1
                self._spent[pid] = self._spent.get(pid, 0) + cpu / 100 * 24 * 2 * 1e7 / count
                self._paths[pid] = exe
                found.append((pid, 1, exe.rsplit("\\", 1)[-1], self._spent[pid], int(memory * 2**20 / count)))
        return found

    def path(self, pid, _started): return self._paths.get(pid, "")

    def close(self, pids, force):
        exe = self._paths[pids[0]]
        self.log.append((exe, force))
        time.sleep(0.3)
        if "Code" in exe and not force:
            return "asking"
        self.programs.pop(exe, None)
        return ""
