"""Processor, memory, graphics card, disks and network."""

import json
import logging
import subprocess
import sys
import threading
from pathlib import Path

import psutil
from iumkit.launch import helper_command

from .battery import Battery
from .gpureader import can_sleep
from .processes import Processes

log = logging.getLogger("vitalium.sensors")


class GpuReader:
    """The graphics card, read by gpureader in a process of its own (see there why).

    Started when the card is first read, let go a while after the window closes so the card of a laptop can sleep.
    Starting it wakes the card and takes half a second or more.
    """

    def __init__(self) -> None:
        self._process = subprocess.Popen(helper_command(Path(__file__).with_name("gpureader.py")), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                         encoding="utf-8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        first = self._answer()
        if "error" in first:
            self.close()
            raise OSError(first["error"])
        self.name = first["name"]

    def _answer(self) -> dict:
        line = self._process.stdout.readline()
        if not line:
            raise OSError("the graphics card reader has stopped")
        return json.loads(line)

    def read(self) -> dict:
        self._process.stdin.write("read\n")
        self._process.stdin.flush()
        return self._answer()

    def close(self) -> None:
        try:
            self._process.stdin.close()  # its input ends: it lets the card go and stops
        except OSError:
            pass
        try:
            self._process.wait(3)
        except subprocess.TimeoutExpired:
            self._process.kill()


class _Starting:
    """Starts the reader on a thread of its own: a sleeping card takes seconds to wake, and the other numbers go on meanwhile."""

    def __init__(self, make) -> None:
        self.reader = None
        self._make, self._lock, self._left = make, threading.Lock(), False
        self._thread = threading.Thread(target=self._run, daemon=True, name="Vitalium graphics card")
        self._thread.start()

    def _run(self) -> None:
        try:
            reader = self._make()
        except (OSError, ValueError) as error:
            log.info("No graphics card to read: %s", error)
            return
        with self._lock:
            if not self._left:
                self.reader = reader
                return
        reader.close()

    def done(self) -> bool:
        return not self._thread.is_alive()

    def leave(self) -> None:
        """Not wanted any more: closed as soon as it is there."""
        with self._lock:
            self._left, reader = True, self.reader
        if reader is not None:
            reader.close()


class Sensors:
    """Windows. Everything but `pulse` is called from the measuring thread."""

    def __init__(self) -> None:
        self.cores = psutil.cpu_count() or 1
        self.processes, self._battery = Processes(), Battery()
        self._gpu: GpuReader | None = None
        self._starting: _Starting | None = None
        self._no_gpu = False
        self._can_sleep: bool | None = None
        self.gpu_name = ""  # known after the first reading

    def gpu_waits(self) -> bool:
        """Reading the card now would first have to start its reader (see GpuReader)."""
        return self._gpu is None and not self._no_gpu

    def gpu_ready(self) -> bool:
        """Starts the card's reader when it does not run. False until it answers; True as well when there is no card to read."""
        if not self.gpu_waits():
            return True
        if self._starting is None:
            self._starting = _Starting(GpuReader)
        if not self._starting.done():
            return False
        self._gpu, self._starting = self._starting.reader, None
        if self._gpu is None:
            self._no_gpu = True
        else:
            self.gpu_name = self._gpu.name
        return True

    def gpu_can_sleep(self) -> bool:
        """Whether reading the card keeps something awake that would sleep on battery."""
        if self._can_sleep is None:
            self._can_sleep = can_sleep()
        return self._can_sleep

    def start(self) -> None:
        psutil.cpu_percent(percpu=True)

    def stop(self) -> None:
        if self._starting is not None:
            self._starting.leave()
            self._starting = None
        if self._gpu is not None:
            self._gpu.close()
            self._gpu = None

    def cpu(self) -> list[float]:
        return psutil.cpu_percent(percpu=True)

    def ram(self) -> tuple[float, float]:
        memory = psutil.virtual_memory()
        return memory.total - memory.available, memory.total

    def gpu(self) -> dict | None:
        if self._gpu is None:
            return None
        try:
            return self._gpu.read()
        except (OSError, ValueError):
            self.stop()  # started again next time
            raise

    def disks(self) -> list[tuple[str, float, float]]:
        found = []
        for disk in psutil.disk_partitions():
            if "fixed" in disk.opts:
                try:
                    use = psutil.disk_usage(disk.mountpoint)
                    found.append((disk.device.rstrip("\\"), use.used, use.total))
                except OSError:
                    continue
        return found

    def disk_bytes(self) -> tuple[int, int]:
        count = psutil.disk_io_counters()
        return (count.read_bytes, count.write_bytes) if count else (0, 0)

    def net_bytes(self) -> dict[str, tuple[int, int]]:
        return {name: (c.bytes_recv, c.bytes_sent) for name, c in psutil.net_io_counters(pernic=True).items() if "loopback" not in name.lower()}

    def started(self) -> float:
        return psutil.boot_time()

    def battery(self) -> dict | None:
        return self._battery.read()


class Pulse:
    """The few numbers behind the tray icon. Very cheap, it runs all the time."""

    def __init__(self) -> None:
        self._battery = Battery() if sys.platform == "win32" else None
        psutil.cpu_percent()

    def read(self) -> tuple[float, float, tuple | None]:
        return psutil.cpu_percent(), psutil.virtual_memory().percent, self._battery.power() if self._battery else None


def make() -> "Sensors":
    if sys.platform == "win32":
        return Sensors()
    from .demo import Demo

    return Demo()
