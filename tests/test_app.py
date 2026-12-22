"""The real interface with made-up numbers. Needs a screen; on Linux it runs under xvfb."""

import pytest
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from vitalium.demo import Demo
from vitalium.main import Vitalium


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(check, ms=8000):
    for _ in range(ms // 20):
        if check():
            return True
        wait(20)
    return False


@pytest.fixture(scope="session")
def qt():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    return app


class App:
    def __init__(self, qt):
        self.demo = Demo()
        self.module = Vitalium(qt, make=lambda: self.demo)
        self.monitor = self.module.monitor

    @property
    def now(self):
        return self.monitor.now

    def open(self, command="show"):
        self.module.handle(command)
        assert until(lambda: self.module.window.root().property("arrival") == 1 and self.now["ready"] and self.monitor.model.rows)

    def closed(self):
        return until(lambda: not self.module.window.isVisible())

    def walk(self):
        def deep(item):
            for child in item.childItems():
                yield child
                yield from deep(child)
        yield from deep(self.module.window.view.contentItem())

    def find(self, name):
        return next(i for i in self.walk() if i.objectName() == name)

    def center(self, item):
        return item.mapToScene(item.boundingRect().center()).toPoint()

    def click(self, name):
        QTest.mouseClick(self.module.window.view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, self.center(self.find(name)))
        wait(400)

    def program(self, name):
        return next(r for r in self.monitor.model.rows if r["name"] == name)

    def hold(self, name, ms):
        row = next(i for i in self.find("list").property("contentItem").childItems() if i.property("under") is not None and i.y() == self.place(name) * 46)
        QTest.mousePress(self.module.window.view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, self.center(row))
        wait(ms)
        QTest.mouseRelease(self.module.window.view, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, self.center(row))

    def place(self, name):
        return [r["name"] for r in self.monitor.model.rows].index(name)


@pytest.fixture
def app(qt, tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("IUM_HOME", str(tmp_path))
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    made = App(qt)
    made.module.settings.set("language", "en")
    yield made
    made.module.stop()
    wait(50)
    assert not [r.getMessage() for r in caplog.records if "QML" in r.getMessage() or "cannot be read" in r.getMessage()]


def test_measures_only_while_open(app):
    app.module.monitor.gpu_kept = 0.3  # the graphics card's reader is let go this long after closing
    wait(300)
    assert app.demo.log == []  # nothing before the first opening
    app.open()
    turn = app.demo.turn
    assert until(lambda: app.demo.turn > turn + 1)
    QTest.keyClick(app.module.window.view, Qt.Key.Key_Escape)
    assert app.closed() and until(lambda: app.demo.log[-1] == "stop")
    turn = app.demo.turn
    wait(1500)
    assert app.demo.turn == turn


def test_battery_and_the_sleeping_graphics_card(app):
    app.open()
    b = app.now["battery"]
    assert b["percentText"] == "73%" and b["healthText"] == "92%" and b["state"].endswith("left") and b["cycles"] == "214 cycles"
    assert app.now["gpuAsleep"] and "gpu" not in app.demo.log
    app.click("wakeGpu")
    assert until(lambda: app.now["gpu"]) and "42 W" in app.now["gpu"]["heat"]
    app.demo.plugged = True
    assert until(lambda: app.now["battery"]["charging"]) and app.now["battery"]["state"].startswith("full in")
    app.demo.has_battery = False
    assert until(lambda: app.now["battery"] is None) and app.now["gpu"]
    wait(100)
    assert not app.find("battery").isVisible()


def test_holding_closes_a_program(app):
    app.open()
    app.click("sort_ram")
    assert app.monitor.byRam and app.monitor.model.rows[0]["name"] == "Javaw"
    app.hold("Discord", 300)  # let go too early
    wait(600)
    assert not [e for e in app.demo.log if isinstance(e, tuple)]
    app.hold("Discord", 1100)
    assert until(lambda: "Discord" not in [r["name"] for r in app.monitor.model.rows])
    app.hold("Windows services", 1100)
    app.hold("Code", 1100)
    assert until(lambda: app.program("Code")["note"] == "asking")
    app.hold("Code", 1100)
    assert until(lambda: "Code" not in [r["name"] for r in app.monitor.model.rows])
    assert [e for e in app.demo.log if isinstance(e, tuple)] == [(r"C:\p\Discord.exe", False), (r"C:\p\Code.exe", False), (r"C:\p\Code.exe", True)]


def test_settings_and_languages(app):
    app.open("settings")
    assert app.module.window.root().property("panel") == "settings"
    plain = app.module._plain.cacheKey()
    wait(300)
    app.click("switch live_icon")
    assert app.module.settings.get("live_icon") is False and app.module.tray.icon().cacheKey() == plain
    app.module.settings.set("language", "tr")
    assert app.now["cpuText"].startswith("%") and app.now["battery"]["state"].endswith("kaldı") and "İşlemci" in app.module.tray.toolTip()
    app.click("backButton")
    assert app.module.window.root().property("panel") == ""


def test_opens_again_after_unloading(app):
    for _ in range(2):
        app.open("here")
        app.module.handle("here")  # the same button closes it
        assert app.closed()
        app.module._unload()
        wait(100)
        assert app.module.window.view is None


def test_click_on_the_tray_icon_does_not_reopen(app):
    app.open()
    app.module.window.clicked_outside()
    assert app.closed()
    app.module.window.outside_at += 0.3  # as if the click had just happened
    app.module.handle("show")
    assert not app.module.window.isVisible()
    wait(800)
    app.open()
