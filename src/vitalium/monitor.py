"""What the interface talks to. It measures only while the window is open."""

import hashlib
import logging
import threading
import time
from pathlib import Path

from iumkit.i18n import I18n
from iumkit.paths import module_root
from PySide6.QtCore import Property, QFileInfo, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtWidgets import QFileIconProvider

from . import sensors
from .processes import closable, group, program_name
from .rows import Rows

log = logging.getLogger("vitalium.monitor")
HISTORY = 30  # seconds in a graph
ROWS = 6
WINDOWS_PARTS = {"system": "part_system", "registry": "part_registry", "memory compression": "part_compression", "memcompression": "part_compression",
                 "secure system": "part_secure", "svchost.exe": "part_services", "dwm.exe": "part_desktop", "explorer.exe": "part_explorer"}


class Icons(QObject):
    """Icons of programs as small PNG files. Made one at a time between two frames."""

    ready = Signal()

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self._folder, self._known, self._wanted = folder, {}, []
        self._provider: QFileIconProvider | None = None
        self._timer = QTimer(self, interval=15)
        self._timer.timeout.connect(self._next)

    def get(self, exe: str) -> str:
        if exe not in self._known:
            self._known[exe] = ""
            self._wanted.append(exe)
            self._timer.start()
        return self._known[exe]

    def _next(self) -> None:
        if not self._wanted:
            self._timer.stop()
            self.ready.emit()
            return
        exe = self._wanted.pop(0)
        try:
            changed = Path(exe).stat().st_mtime_ns
        except OSError:
            return
        target = self._folder / (hashlib.blake2b(f"1|{exe}|{changed}".encode(), digest_size=12).hexdigest() + ".png")
        if not target.exists():
            self._provider = self._provider or QFileIconProvider()
            image = self._provider.icon(QFileInfo(exe)).pixmap(48, 48)
            target.parent.mkdir(parents=True, exist_ok=True)
            if image.isNull() or not image.save(str(target), "PNG"):
                return
        self._known[exe] = QUrl.fromLocalFile(str(target)).toString()


class Monitor(QObject):
    # The graphics card's reader is slow to start and holds up drawing meanwhile (see sensors.Nvidia), so:
    gpu_kept = 60.0  # seconds it stays after closing: opening again soon does not start it again
    gpu_after = 0.9  # seconds after opening before it may be started: not while the window is arriving

    changed = Signal()
    closeRequested = Signal()
    _measured = Signal(object)
    _listed = Signal(object)
    _closed = Signal(str, str)

    def __init__(self, i18n: I18n, make=sensors.make) -> None:
        super().__init__()
        self._i18n, self._make = i18n, make
        self.model = Rows()
        self._icons = Icons(module_root("vitalium") / "icons")
        self._icons.ready.connect(self._sort)
        self._raw: dict = {}
        self._history: dict[str, list[float]] = {"cpu": [], "ram": [], "gpu": [], "net": [], "watts": []}
        self._count = 0
        self._groups: dict[str, dict] = {}
        self._notes: dict[str, dict] = {}
        self._force: dict[str, float] = {}  # program that may be asking to save -> until when it can be forced
        self._by_ram = self._held = False
        self.gpu_always = False  # the user wants the graphics card read on battery too
        self.wake_gpu = False  # on battery the graphics card is left asleep unless asked for
        self._again = False
        self._quit = False
        self._active, self._poke = threading.Event(), threading.Event()
        self.sensors = None
        self._measured.connect(self._take)
        self._listed.connect(self._take_list)
        self._closed.connect(self._after_close)
        i18n.changed.connect(self._texts_changed)
        self._thread = threading.Thread(target=self._measure, daemon=True, name="measure")
        self._thread.start()

    # --- measuring thread ---
    def _measure(self) -> None:
        failed: set[str] = set()

        def attempt(name, work, otherwise):
            try:
                return work()
            except Exception as error:  # noqa: BLE001  (one broken sensor must not stop the others)
                if name not in failed:
                    failed.add(name)
                    log.warning("%s cannot be read: %s: %s", name, type(error).__name__, error)
                return otherwise

        while True:
            self._active.wait()
            if self._quit:
                return
            opened = time.monotonic()
            if self.sensors is None:
                self.sensors = attempt("sensors", self._make, None)
                if self.sensors is None:
                    time.sleep(5)
                    continue
            s = self.sensors
            attempt("processor", s.start, None)
            disk, net, then = attempt("disk speed", s.disk_bytes, (0, 0)), attempt("network", s.net_bytes, {}), time.monotonic()
            before, before_at = {(p[0], p[1]): p[3] for p in attempt("programs", s.processes.read, [])}, then
            started, first, turn = attempt("start time", s.started, time.time()), True, 0
            self._poke.wait(0.45)  # the first numbers come quickly
            while self._active.is_set() and not self._quit:
                self._poke.clear()
                now = time.monotonic()
                seconds = max(0.05, now - then)
                cores = attempt("processor", s.cpu, [0.0]) or [0.0]
                used, total = attempt("memory", s.ram, (0, 1))
                new_disk, new_net = attempt("disk speed", s.disk_bytes, disk), attempt("network", s.net_bytes, net)
                # VPNs and virtual adapters count the same traffic again, so only the busiest one is taken
                down, up = max(((max(0, g - net[k][0]) / seconds, max(0, y - net[k][1]) / seconds) for k, (g, y) in new_net.items() if k in net), key=sum, default=(0, 0))
                battery = attempt("battery", s.battery, None)
                asleep = bool(battery) and battery["state"] == "on_battery" and not self.wake_gpu and not self.gpu_always and attempt("graphics card", s.gpu_can_sleep, True)
                if asleep:
                    attempt("graphics card", s.stop, None)
                early = not self.wake_gpu and now - opened < self.gpu_after and attempt("graphics card", s.gpu_waits, False)
                waiting = not asleep and (early or not attempt("graphics card", s.gpu_ready, True))
                values = {"cores": [round(c) for c in cores], "cpu": sum(cores) / len(cores), "used": used, "total": total, "battery": battery, "gpuAsleep": asleep,
                          "gpuWaiting": waiting, "gpuName": s.gpu_name, "gpu": None if asleep or waiting else attempt("graphics card", s.gpu, None), "down": down, "up": up, "read": max(0, new_disk[0] - disk[0]) / seconds,
                          "write": max(0, new_disk[1] - disk[1]) / seconds, "uptime": int(time.time() - started), "first": first}
                if first or turn % 10 == 0:
                    values["disks"] = attempt("disks", s.disks, [])
                disk, net, then = new_disk, new_net, now
                self._measured.emit(values)
                if first or turn % 2 == 0 or self._again:
                    self._again = False
                    processes = attempt("programs", s.processes.read, [])
                    at = time.monotonic()
                    self._listed.emit(group(processes, before, at - before_at, s.cores, s.processes.path))
                    before, before_at = {(p[0], p[1]): p[3] for p in processes}, at
                first = False
                turn += 1
                self._poke.wait(max(0.05, 1 - (time.monotonic() - now)))
            if not self._active.wait(self.gpu_kept) or self._quit:  # not opened again in time
                attempt("graphics card", s.stop, None)

    # --- interface thread ---
    def _number(self, value: float, digits: int = 1) -> str:
        return f"{value:.{digits}f}".replace(".", self._i18n.text("decimal"))

    def size(self, size: float) -> str:
        for unit, one in (("TB", 2**40), ("GB", 2**30), ("MB", 2**20)):
            if size >= one:
                return self._number(size / one, 1 if size / one < 100 and unit != "MB" else 0) + " " + unit
        return f"{size / 1024:.0f} KB"

    def _of(self, used: float, total: float) -> str:
        return f"{self.size(used).split()[0]} / {self.size(total)}" if self.size(used)[-2:] == self.size(total)[-2:] else f"{self.size(used)} / {self.size(total)}"

    def percent(self, value: float) -> str:
        return self._i18n.text("percent", value=self._number(value, 1 if value < 10 else 0))

    def duration(self, minutes: int) -> str:
        days, minutes = divmod(minutes, 1440)
        t = self._i18n.text
        return " ".join([*([t("days", n=days)] if days else []), *([t("hours", n=minutes // 60)] if minutes >= 60 or days else []), t("minutes", n=minutes % 60)])

    def _take(self, values: dict) -> None:
        if values["first"]:
            self._raw = {}
            for points in self._history.values():
                points.clear()
        gpu, battery = values["gpu"], values["battery"]
        for key, value in (("cpu", values["cpu"]), ("ram", values["used"] / values["total"] * 100), ("gpu", gpu["load"] if gpu else 0), ("net", values["down"]),
                           ("watts", (battery or {}).get("watts") or 0)):
            self._history[key] = [*self._history[key][-HISTORY:], round(value, 1)]
        self._raw = {**self._raw, **values}
        self._count += 1
        self.changed.emit()

    def _now(self) -> dict:
        """Numbers and texts in the chosen language."""
        raw, h = self._raw, self._history
        if not raw:
            return {"count": self._count, "ready": False, "cpu": 0, "cpuText": "", "ram": 0, "ramText": "", "ramOf": "", "cores": [], "cpuG": [], "ramG": [], "gpuG": [], "netG": [], "wattsG": [],
                    "gpu": None, "gpuAsleep": False, "battery": None, "disks": [], "read": "", "write": "", "down": "", "up": "", "uptime": ""}
        speed = lambda v: self._i18n.text("per_second", size=self.size(v))
        whole = lambda v: self._i18n.text("percent", value=round(v))
        gpu, battery, ram = raw["gpu"], raw["battery"], raw["used"] / raw["total"] * 100
        if not gpu and raw.get("gpuWaiting"):  # its place is kept, the numbers come a moment later
            gpu = {"name": raw["gpuName"], "load": "–", "memory": 0, "memoryText": "", "hot": False, "heat": ""}
        elif gpu:
            gpu = {"name": gpu["name"], "load": whole(gpu["load"]), "memory": gpu["used"] / gpu["total"] * 100 if gpu["total"] else 0,
                   "memoryText": self._of(gpu["used"], gpu["total"]) if gpu["total"] else "", "hot": (gpu["heat"] or 0) >= 80,
                   "heat": " · ".join([*([f"{gpu['heat']} °C"] if gpu["heat"] is not None else []), *([f"{gpu['watts']:.0f} W"] if gpu.get("watts") else [])])}
        if battery:
            left = self.duration(battery["minutes"]) if battery["minutes"] else ""
            charging = battery["state"] == "charging"
            battery = {"percent": battery["percent"], "percentText": whole(battery["percent"]), "plugged": battery["plugged"], "charging": charging, "low": not battery["plugged"] and battery["percent"] <= 20,
                       "state": self._i18n.text("until_full" if charging else "left", time=left) if left else self._i18n.text("battery_" + battery["state"]),
                       "watts": self._number(battery["watts"], 1 if battery["watts"] < 100 else 0) + " W" if battery["watts"] else "",
                       "health": battery["health"] or 0, "healthText": whole(battery["health"]) if battery["health"] else "",
                       "capacity": f"{self._number(battery['full'])} / {self._number(battery['designed'])} Wh" if battery["health"] else "",
                       "cycles": self._i18n.text("cycles", n=battery["cycles"]) if battery["cycles"] else ""}
        return {"count": self._count, "ready": True, "cpu": raw["cpu"], "cpuText": whole(raw["cpu"]), "ram": ram, "ramText": whole(ram), "ramOf": self._of(raw["used"], raw["total"]), "cores": raw["cores"],
                "cpuG": h["cpu"], "ramG": h["ram"], "gpuG": h["gpu"], "netG": h["net"], "wattsG": h["watts"], "gpu": gpu, "gpuAsleep": raw["gpuAsleep"], "battery": battery,
                "disks": [{"name": n, "share": used / total * 100 if total else 0, "text": self._i18n.text("free", size=self.size(total - used))} for n, used, total in raw.get("disks", [])],
                "read": speed(raw["read"]), "write": speed(raw["write"]), "down": speed(raw["down"]), "up": speed(raw["up"]), "uptime": self._i18n.text("up_for", time=self.duration(raw["uptime"] // 60))}

    now = Property("QVariantMap", lambda self: self._now(), notify=changed)
    programs = Property(QObject, lambda self: self.model, constant=True)
    byRam = Property(bool, lambda self: self._by_ram, notify=changed)

    def _take_list(self, groups: dict) -> None:
        # The processor share is smoothed, or the order would jump with every measurement
        for key, g in groups.items():
            old = self._groups.get(key)
            g["smooth"] = g["cpu"] if old is None else old["smooth"] * 0.45 + g["cpu"] * 0.55
        self._groups = groups
        for key in [k for k in self._notes if k not in groups]:
            del self._notes[key]
        self._sort()

    def _sort(self) -> None:
        if self._held:  # no row may slip away from under the finger
            return
        weight = (lambda g: g["ram"]) if self._by_ram else (lambda g: g["smooth"])
        top = sorted(self._groups.values(), key=lambda g: (-weight(g), g["id"]))[:ROWS]
        most = max((weight(g) for g in top), default=0) or 1
        rows = []
        for g in top:
            part = WINDOWS_PARTS.get(g["raw"].lower())
            rows.append({"id": g["id"], "name": self._i18n.text(part) if part else program_name(g["exe"] or g["raw"]), "icon": self._icons.get(g["exe"]) if g["exe"] else "",
                         "count": len(g["pids"]), "cpu": self.percent(g["smooth"]), "ram": self.size(g["ram"]), "share": round(weight(g) / most, 3),
                         "closable": closable(g["exe"], g["pids"]), "note": "", "busy": False, **self._notes.get(g["id"], {})})
        self.model.apply(rows)

    def _texts_changed(self) -> None:
        self._sort()
        self.changed.emit()

    def _after_close(self, key: str, result: str) -> None:
        if result == "asking":
            self._force[key] = time.monotonic() + 30
        else:
            self._force.pop(key, None)
        if result:
            self._notes[key] = {"note": result, "busy": False}
        else:  # gone, no need to wait for the next measurement
            self._notes.pop(key, None)
            self._groups.pop(key, None)
        self._sort()
        self._again = True
        self._poke.set()

    @Slot(bool)
    def sortByRam(self, on: bool) -> None:
        self._by_ram = on
        self.changed.emit()
        self._sort()

    @Slot(bool)
    def hold(self, on: bool) -> None:
        self._held = on

    @Slot(str)
    def closeProgram(self, key: str) -> None:
        self._held = False
        g = self._groups.get(key)
        if g is None or not closable(g["exe"], g["pids"]) or self._notes.get(key, {}).get("busy"):
            return
        force = time.monotonic() < self._force.get(key, 0)
        self._notes[key] = {"note": "closing", "busy": True}
        self._sort()

        def work() -> None:
            try:
                result = self.sensors.processes.close(list(g["pids"]), force)
            except Exception:
                log.exception("A program could not be closed")
                result = "not_closed"
            self._closed.emit(key, result)

        threading.Thread(target=work, daemon=True).start()

    @Slot()
    def wakeGpu(self) -> None:
        self.wake_gpu = True
        self._poke.set()

    @Slot()
    def close(self) -> None:
        self.closeRequested.emit()

    def run(self, on: bool) -> None:
        if on:
            self._notes = {k: v for k, v in self._notes.items() if v["busy"]}
            self._held = self.wake_gpu = False
            self._poke.clear()
            self._active.set()
        else:
            self._active.clear()
            self._poke.set()

    def stop(self) -> None:
        self._quit = True
        self._active.set()
        self._poke.set()
        self._thread.join(3)
