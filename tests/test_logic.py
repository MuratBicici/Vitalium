import ctypes
import json
import os
import re
import struct
import sys
from pathlib import Path

import pytest
from iumkit import i18n as engine_texts
from PySide6.QtCore import QRect

from vitalium import battery, processes
from vitalium.battery import CHARGING, DISCHARGING, ONLINE, RELATIVE, Pack, summary
from vitalium.main import WIDTH, place

HERE = Path(__file__).resolve().parent.parent / "src" / "vitalium"


def info(capabilities=0, designed=90000, full=81000, cycles=214):
    return struct.pack("<IB3s4s6I", capabilities, 1, b"", b"LION", designed, full, 0, 0, 0, cycles)


def test_battery_answer_is_decoded():
    assert len(info()) == 36
    pack = battery.decode(info(), struct.pack("<IIIi", DISCHARGING, 40000, 15000, -20000))
    assert pack == Pack(DISCHARGING, 90000, 81000, 40000, -20000, 214)
    unknown = battery.decode(info(cycles=0xFFFFFFFF), struct.pack("<IIIi", ONLINE, 0xFFFFFFFF, 0, -0x80000000))
    assert (unknown.now, unknown.rate, unknown.cycles) == (None, None, 0)
    relative = battery.decode(info(RELATIVE, 100, 90), struct.pack("<IIIi", DISCHARGING, 50, 0, -5))
    assert (relative.designed, relative.rate) == (None, None)


def test_battery_summary():
    s = summary([Pack(DISCHARGING, 90000, 81000, 40000, -20000, 214)], 49, False, None)
    assert (s["state"], s["health"], s["watts"], s["minutes"]) == ("on_battery", 90, 20, 120)
    assert summary([Pack(DISCHARGING, 90000, 81000, 40000, -20000, 1)], 49, False, 5400)["minutes"] == 90  # Windows' own estimate wins
    s = summary([Pack(ONLINE | CHARGING, 90000, 81000, 41000, 40000, 1)], 51, True, None)
    assert (s["state"], s["minutes"]) == ("charging", 60)
    assert summary([Pack(ONLINE, 90000, 81000, 64000, 0, 1)], 79, True, None)["state"] == "plugged"  # charge limit
    assert summary([Pack(ONLINE, 90000, 93000, 93000, 0, 1)], 100, True, None)["health"] == 100
    s = summary([], 40, False, None)  # Windows knows the charge, the battery says nothing
    assert (s["state"], s["health"], s["watts"], s["minutes"]) == ("on_battery", None, None, None)
    two = [Pack(DISCHARGING, 50000, 40000, 20000, -8000, 10), Pack(0, 30000, 24000, 24000, 0, 99)]
    s = summary(two, 68, False, None)
    assert (s["health"], s["watts"], s["cycles"], s["minutes"]) == (80, 8, 99, 330)


def test_process_list_is_decoded():
    def entry(pid, name, spent, memory, last=False):
        return pid, name.encode("utf-16-le"), spent, memory, last

    entries = [entry(0, "", 5, 0), entry(4, "System", 10, 1000), entry(77, "öğe.exe", 300, 5000, True)]
    data = bytearray()
    size = 256
    for pid, name, spent, memory, last in entries:
        block = bytearray(size)
        struct.pack_into("<IIq", block, 0, 0 if last else size, 1, memory)
        struct.pack_into("<qqq", block, 32, 123, spent, 1)
        struct.pack_into("<HHIQ", block, 56, len(name), len(name), 0, 0x7000_0000 + len(data) + 128 if name else 0)
        struct.pack_into("<Q", block, 80, pid)
        block[128:128 + len(name)] = name
        data += block
    assert processes.decode(bytes(data), 0x7000_0000) == [(4, 123, "System", 11, 1000), (77, 123, "öğe.exe", 301, 5000)]


def test_programs_are_grouped():
    now = [(1, 9, "a.exe", 3e7, 100), (2, 9, "a.exe", 1e7, 50), (3, 9, "System", 0, 7)]
    groups = processes.group(now, {(1, 9): 1e7, (2, 8): 0}, 2, 4, lambda pid, _s: "" if pid == 3 else r"C:\x\a.exe")
    a = groups[r"c:\x\a.exe"]
    assert (a["pids"], a["ram"], a["cpu"]) == ([1, 2], 150, 25)  # pid 2 is new, its older work does not count
    assert groups["system"]["exe"] == ""


def test_what_can_be_closed(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    assert processes.closable(r"C:\Games\game.exe", [1])
    for exe, pids in ((r"C:\Windows\System32\svchost.exe", [1]), ("", [1]), (r"C:\Windows\explorer.exe", [1]), (r"C:\x\python.exe", [1, os.getpid()]),
                      (r"C:\ProgramData\Microsoft\Windows Defender\x\MsMpEng.exe", [1])):
        assert not processes.closable(exe, pids)


def test_service_behind_a_process():
    running = {10: (5, "app.exe"), 5: (1, "host.exe"), 20: (6, "x.exe"), 6: (1, "svchost.exe")}
    assert processes.service_of(10, running, {5: ["Host"]}) == "Host"
    assert processes.service_of(10, running, {5: ["A", "B"]}) == ""
    assert processes.service_of(20, running, {6: ["Shared"]}) == ""


@pytest.mark.parametrize("anchor, below", [(QRect(1500, 1030, 24, 24), True), (QRect(1600, 5, 20, 20), False), (QRect(0, 1040, 1, 1), True)])
def test_window_stays_on_the_screen(anchor, below):
    screen = QRect(0, 36, 1707, 983)
    area, properties = place(anchor, screen)
    assert screen.contains(area) and area.width() == WIDTH and properties["fromBottom"] is below


def test_every_text_exists_in_every_language():
    languages = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (HERE / "lang").glob("*.json")}
    used = {"cpu", "ram", "battery", "decimal", "closing", "asking", "not_closed", "refused", "tray_open", "battery_charging", "battery_on_battery", "battery_full", "battery_plugged", "until_full", "left"}
    for file in (HERE / "qml").glob("*.qml"):
        used |= set(re.findall(r"(?:\bt|\.t)\.(\w+)", file.read_text(encoding="utf-8")))
    source = (HERE / "monitor.py").read_text(encoding="utf-8")
    used |= set(re.findall(r"""(?:text|\bt)\("(\w+)\"""", source)) | set(re.findall(r'"(part_\w+)"', source))
    used.discard("battery_")  # completed with the state
    for name, texts in languages.items():
        shared = json.loads((Path(engine_texts.__file__).parent / "lang" / f"{name}.json").read_text(encoding="utf-8"))
        assert not used - set(texts) - set(shared), name
        assert set(texts) == set(languages["en"]), name
        assert all(sorted(re.findall(r"{\w+}", texts[k])) == sorted(re.findall(r"{\w+}", languages["en"][k])) for k in texts), name


def test_pointers_are_64_bit():
    assert ctypes.sizeof(ctypes.c_void_p) == 8  # the structures in battery.py rely on it


def test_graphics_card_reader_is_kept_and_started_late(tmp_path, monkeypatch):
    """Starting the reader holds up drawing: not while the window arrives, and not again when it is opened soon after closing."""
    import time

    from iumkit.i18n import I18n
    from PySide6.QtCore import QCoreApplication

    from vitalium.demo import Demo
    from vitalium.main import HERE
    from vitalium.monitor import Monitor

    monkeypatch.setenv("IUM_HOME", str(tmp_path))
    app = QCoreApplication.instance() or QCoreApplication([])

    class Card(Demo):
        awake, gpu_name = False, ""  # the name is known after the first reading, as in sensors.Sensors

        def gpu_waits(self):
            return not self.awake

        def gpu(self):
            self.awake, self.gpu_name = True, "RTX 5070 Ti Laptop GPU"
            return super().gpu()

        def stop(self):
            self.awake = False
            super().stop()

    card = Card()
    card.plugged = True  # on battery the card is not read at all
    monitor = Monitor(I18n(HERE / "lang"), make=lambda: card)
    monitor.gpu_kept, monitor.gpu_after = 1.0, 0.6
    monitor._icons.get = lambda exe: ""  # program icons need a full QApplication; not what is tested here

    def until(check, seconds=6.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            if check():
                return True
            time.sleep(0.01)
        return False

    try:
        opened = time.monotonic()
        monitor.run(True)
        assert until(lambda: monitor._now()["ready"])
        now = monitor._now()  # first numbers: the card keeps its place, without numbers yet
        assert "gpu" not in card.log and now["gpu"]["load"] == "–" and now["gpu"]["name"] == ""
        assert until(lambda: "gpu" in card.log) and time.monotonic() - opened >= 0.6
        assert until(lambda: monitor._now()["gpu"]["load"] != "–")
        monitor.run(False)
        time.sleep(0.4)
        assert "stop" not in card.log  # kept for a while
        card.log.clear()
        monitor.run(True)  # opened again soon: read at once, no new start
        assert until(lambda: "gpu" in card.log) and card.awake
        monitor.run(False)
        assert until(lambda: "stop" in card.log, 3)  # let go after gpu_kept
        assert not card.awake
        card.log.clear()
        monitor.run(True)  # later: started late again, now with its name already known
        assert until(lambda: monitor._now()["ready"] and monitor._raw.get("gpuWaiting"))
        assert monitor._now()["gpu"]["name"] == "RTX 5070 Ti Laptop GPU" and "gpu" not in card.log
        monitor.run(False)
    finally:
        monitor.stop()
    assert card.log[-1] == "stop"  # let go when quitting


def test_graphics_card_is_read_in_a_process_of_its_own():
    """nvml.dll in the window's process held up drawing; the card is read by a helper process instead."""
    import psutil

    from vitalium.sensors import GpuReader

    try:
        reader = GpuReader()
    except OSError as error:
        pytest.skip(f"no graphics card here: {error}")
    helper = psutil.Process(reader._process.pid)
    try:
        assert reader.name
        first, second = reader.read(), reader.read()
        assert first["name"] == second["name"] == reader.name and 0 <= second["load"] <= 100 and second["total"] > 0
        assert "nvml.dll" not in {m.path.rsplit("\\", 1)[-1].lower() for m in psutil.Process().memory_maps()}  # not in this process
    finally:
        reader.close()
    assert not helper.is_running() or helper.status() == psutil.STATUS_ZOMBIE  # stopped when its input ended


def test_which_card_and_how_busy():
    from vitalium import gpureader as g

    inside = {"name": "Intel Graphics", "discrete": False, "own": 128 * 2**20}
    beside = {"name": "Radeon RX 7800 XT", "discrete": True, "own": 16 * 2**30}
    assert g.choose([inside, beside]) is beside and g.choose([inside]) is inside and g.choose([]) is None
    screen = {"name": "", "luid": "luid_0x0_0x11"}  # a virtual computer has one that only shows
    known = [{"name": "Radeon", "luid": "luid_0x0_0xAB"}, screen, {"name": "Arc", "luid": "luid_0x0_0xCD"}]
    assert [c["name"] for c in g.counted(known, [("luid_0x0_0xab_phys_0", 0.0), ("luid_0x0_0x11_phys_0", 0.0)])] == ["Radeon"] and g.counted([screen], []) == []
    assert g.short("Intel(R) Arc(TM) Graphics") == "Intel Arc Graphics" and g.short("AMD Radeon(TM) 780M") == "Radeon 780M" and g.short("NVIDIA GeForce RTX 5070") == "RTX 5070"
    rows = [("pid_1_luid_0x0_0xAB_phys_0_eng_0_engtype_3D", 30.0), ("pid_2_luid_0x0_0xAB_phys_0_eng_0_engtype_3D", 25.0),
            ("pid_1_luid_0x0_0xAB_phys_0_eng_5_engtype_VideoDecode", 40.0), ("pid_9_luid_0x0_0xCD_phys_0_eng_0_engtype_3D", 99.0)]
    assert g.busiest(rows, "luid_0x0_0xab") == 55.0  # the programs of one engine together, not the engines
    assert g.busiest(rows + rows[:2] * 2, "luid_0x0_0xAB") == 100.0 and g.busiest([], "luid_0x0_0xAB") == 0.0


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own numbers")
def test_any_makers_card_is_read_from_windows():
    import time

    from vitalium.gpureader import AnyCard, can_sleep

    try:
        card = AnyCard()
    except OSError as error:
        pytest.skip(f"no graphics card here: {error}")
    try:
        time.sleep(0.3)
        now = card.read()
        assert now["name"] == card.name and 0 <= now["load"] <= 100 and 0 <= now["used"] and now["total"] > 0 and now["watts"] is None
        assert now["heat"] is None or 0 < now["heat"] < 120
    finally:
        card.close()
    assert can_sleep() in (True, False)


def test_the_processors_own_graphics_are_read_on_battery(tmp_path, monkeypatch):
    import time

    from iumkit.i18n import I18n
    from PySide6.QtCore import QCoreApplication

    from vitalium.demo import Demo
    from vitalium.main import HERE
    from vitalium.monitor import Monitor

    monkeypatch.setenv("IUM_HOME", str(tmp_path))
    app = QCoreApplication.instance() or QCoreApplication([])
    for sleeps in (True, False):
        card = Demo()  # on battery
        card.gpu_can_sleep = lambda sleeps=sleeps: sleeps
        monitor = Monitor(I18n(HERE / "lang"), make=lambda card=card: card)
        monitor._icons.get = lambda exe: ""
        try:
            monitor.run(True)
            end = time.monotonic() + 5
            while time.monotonic() < end and not monitor._now()["ready"]:
                app.processEvents()
                time.sleep(0.01)
            assert monitor._now()["gpuAsleep"] is sleeps and ("gpu" in card.log) is not sleeps
        finally:
            monitor.stop()


def test_a_card_that_wakes_slowly_holds_nothing_up(monkeypatch):
    import time

    from vitalium import sensors

    class Slow:
        name, closed = "RTX", 0

        def __init__(self):
            time.sleep(0.4)

        def read(self):
            return {"load": 7}

        def close(self):
            Slow.closed += 1

    monkeypatch.setattr(sensors, "GpuReader", Slow)
    s = sensors.Sensors()
    started = time.monotonic()
    assert not s.gpu_ready() and not s.gpu_ready() and s.gpu() is None
    assert time.monotonic() - started < 0.2
    time.sleep(0.6)
    assert s.gpu_ready() and s.gpu() == {"load": 7} and s.gpu_name == "RTX"
    s.stop()
    assert Slow.closed == 1 and s.gpu_waits()
    s.gpu_ready()
    s.stop()  # closed again while the card is still waking: its reader goes as soon as it is there
    time.sleep(0.6)
    assert Slow.closed == 2 and s.gpu_waits()

    def none():
        raise OSError("no graphics card")

    monkeypatch.setattr(sensors, "GpuReader", none)
    s.gpu_ready()
    time.sleep(0.2)
    assert s.gpu_ready() and s.gpu() is None and not s.gpu_waits()
