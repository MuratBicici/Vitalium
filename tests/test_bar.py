"""Vitalium inside a host and its rings on the bar, on Qt's offscreen platform: nothing appears on the screen."""

import json
import os
import subprocess
import sys
import textwrap

from iumkit.manifest import Manifest
from PySide6.QtCore import QRect

from vitalium.main import HERE, Live, place


def test_manifest_brings_the_rings():
    manifest = Manifest.load(HERE / "module.json")
    assert manifest.entry == "vitalium.main:Vitalium"
    assert [(p.id, p.capsule) for p in manifest.bar] == [("rings", "right")]
    assert all((HERE / p.qml).is_file() for p in manifest.bar)


def test_live_numbers_change_only_when_they_change():
    live, seen = Live(), []
    live.changed.connect(lambda: seen.append(1))
    live.set(12.34, 50.0, None)
    live.set(12.34, 50.0, None)
    assert (live.cpu, live.ram, live.battery, live.plugged, len(seen)) == (12.3, 50.0, -1, False, 1)
    live.set(12.34, 50.0, (80, True, None))
    assert (live.battery, live.plugged, len(seen)) == (80, True, 2)


def test_window_opens_under_a_bar_piece():
    area, properties = place(QRect(1500, 0, 60, 28), QRect(0, 36, 1707, 1031))
    assert properties == {"fromBottom": False} and area.top() == 36 and area.right() <= 1706


def test_inside_a_host_with_its_rings(tmp_path):
    script = tmp_path / "offscreen.py"
    script.write_text(textwrap.dedent("""
        import json, time
        from pathlib import Path
        import iumkit
        from PySide6.QtCore import Property, QObject, QPointF, Qt, QUrl
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine
        from PySide6.QtQuick import QQuickItem, QQuickWindow
        from PySide6.QtTest import QTest
        app = QGuiApplication([])
        from iumkit.theme import Theme
        from vitalium.main import HERE, Vitalium

        class Host:
            theme = Theme()

        class Bar(QObject):
            height = Property(int, lambda self: 28, constant=True)

        def events(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                app.processEvents()

        host, bar = Host(), Bar()
        module = Vitalium(app, host=host)
        opened = []
        module.open_at = lambda command, anchor: opened.append(command)
        engine = QQmlEngine()
        engine.addImportPath(str(Path(iumkit.__file__).parent / "qml"))
        context = QQmlContext(engine.rootContext())
        for name, value in {**module.piece_context(), "bar": bar}.items():
            context.setContextProperty(name, value)
        component = QQmlComponent(engine, QUrl.fromLocalFile(str(HERE / module.manifest.bar[0].qml)))
        rings = component.create(context)
        window = QQuickWindow()
        window.resize(300, 36)
        rings.setParentItem(window.contentItem())
        app.processEvents()
        shown = {r.objectName(): r.isVisible() for r in rings.findChildren(QQuickItem) if r.objectName().startswith("ring_")}
        width = rings.implicitWidth()
        for key in ("ring_ram", "ring_battery"):
            module.settings.set(key, False)
        events(0.1)
        fewer = {r.objectName(): r.isVisible() for r in rings.findChildren(QQuickItem) if r.objectName().startswith("ring_")}
        module.settings.set("ring_cpu", False)
        events(0.1)
        fewer["last one stays"] = rings.implicitWidth() > 20
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rings.mapToScene(QPointF(8, 10)).toPoint())
        app.processEvents()
        print(json.dumps({"tray": module.tray is None, "errors": component.errorString(), "shown": shown, "battery": module.live.battery,
                          "cpu": module.live.cpu, "width": width, "fewer": fewer, "height": rings.height(), "opened": opened}))
        module.stop()
    """))
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "IUM_HOME": str(tmp_path / "ium")}
    done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["tray"] and result["errors"] == "", result
    assert result["shown"]["ring_cpu"] and result["shown"]["ring_ram"]
    assert result["shown"]["ring_battery"] == (result["battery"] >= 0)  # only on a computer with a battery
    assert 0 <= result["cpu"] <= 100 and result["width"] > 40 and result["height"] == 28
    assert result["fewer"] == {"ring_cpu": True, "ring_ram": False, "ring_battery": False, "last one stays": True}
    assert result["opened"] == ["show"]
