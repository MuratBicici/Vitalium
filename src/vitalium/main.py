"""Puts the engine, the measurements, the live tray icon and the bar piece together."""

from pathlib import Path
from typing import ClassVar

from iumkit.desktop import light_taskbar
from iumkit.manifest import Manifest
from iumkit.module import Module, run
from PySide6.QtCore import Property, QObject, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QIcon, QImage, QPainter, QPen, QPixmap

from .monitor import Monitor
from .sensors import Pulse

HERE = Path(__file__).resolve().parent
WIDTH = 452


def ring_icon(cpu: float, ram: float, outer: str, inner: str, light: bool) -> QIcon:
    """Two rings: the processor outside, the memory inside."""
    icon = QIcon()
    for size in (16, 20, 24, 32, 40, 48):
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(size / 32, size / 32)
        for value, radius, color in ((cpu, 13.2, outer), (ram, 6.9, inner)):
            box = QRectF(QPointF(16 - radius, 16 - radius), QPointF(16 + radius, 16 + radius))
            p.setPen(QPen(QColor(0, 0, 0, 46) if light else QColor(255, 255, 255, 56), 4.2))
            p.drawEllipse(box)
            ink = QColor(color)
            if light:  # the colours are made for a dark background
                ink = QColor.fromHslF(max(0.0, ink.hslHueF()), ink.hslSaturationF(), 0.38)
            p.setPen(QPen(ink, 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            if value >= 1:
                p.drawArc(box, 90 * 16, -round(min(100, value) * 3.6 * 16))
        p.end()
        icon.addPixmap(QPixmap.fromImage(image))
    return icon


def place(anchor: QRect, screen: QRect) -> tuple[QRect, dict]:
    """Where the window goes: next to the anchor, on the side of the screen that is closer. Both in the same coordinates."""
    height = min(screen.height(), 1120)
    below = anchor.center().y() > screen.center().y()
    left = max(screen.left(), min(anchor.center().x() - WIDTH // 2, screen.right() + 1 - WIDTH))
    top = screen.bottom() + 1 - height if below else screen.top()
    return QRect(left, top, WIDTH, height), {"fromBottom": below}


class Live(QObject):
    """The numbers of the tray icon, for the bar piece. In QML: `pulse.cpu`, `pulse.ram`, `pulse.battery` (-1: none), `pulse.plugged`."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._values = (0.0, 0.0, -1, False)

    def set(self, cpu: float, ram: float, battery: tuple | None) -> None:
        values = (round(cpu, 1), round(ram, 1), battery[0] if battery else -1, bool(battery and battery[1]))
        if values != self._values:
            self._values = values
            self.changed.emit()

    cpu = Property(float, lambda self: self._values[0], notify=changed)
    ram = Property(float, lambda self: self._values[1], notify=changed)
    battery = Property(int, lambda self: self._values[2], notify=changed)
    plugged = Property(bool, lambda self: self._values[3], notify=changed)


class Vitalium(Module):
    defaults: ClassVar[dict] = {"shortcut": "ctrl+alt+h", "live_icon": True, "ring_cpu": True, "ring_ram": True, "ring_battery": True, "gpu_on_battery": False}

    def __init__(self, qt, manifest=None, folder=HERE, make=None, host=None) -> None:
        super().__init__(qt, manifest or Manifest.load(HERE / "module.json"), folder, host=host)
        self.monitor = Monitor(self.i18n, make) if make else Monitor(self.i18n)
        self.monitor.closeRequested.connect(self._close)
        self.monitor.gpu_always = self.settings.get("gpu_on_battery")
        self._pulse = Pulse()
        self.live = Live()
        self._drawn = None
        self._tips = ""
        self._plain = self.tray.icon() if self.tray else None
        self._turn = 0
        self._clock = QTimer(self, interval=2000)
        self._clock.timeout.connect(self._beat)
        self._clock.start()
        self.theme.changed.connect(self._beat)
        self.i18n.changed.connect(self._beat)
        self.settings.changed.connect(self._setting)
        self._beat()

    def _setting(self, key: str) -> None:
        if key == "live_icon":
            self._beat()
        elif key == "gpu_on_battery":
            self.monitor.gpu_always = self.settings.get(key)

    def _beat(self) -> None:
        if self._turn % 15 == 0:
            self.theme.follow_wallpaper()
        self._turn += 1
        cpu, ram, battery = self._pulse.read()
        self.live.set(cpu, ram, battery)
        if self.tray is None:  # inside a host: the bar piece shows the numbers
            return
        t = self.i18n.text
        tips = [f"{t('cpu')}  {t('percent', value=round(cpu))}", f"{t('ram')}  {t('percent', value=round(ram))}", *([f"{t('battery')}  {t('percent', value=battery[0])}"] if battery else [])]
        if tips != self._tips:
            self._tips = tips
            self.tray.setToolTip("\n".join(tips))
        colors = self.theme.colors
        # Steps of 4 %: the eye sees no more at this size, and the icon is drawn less often
        look = (round(cpu / 4) * 4, round(ram / 4) * 4, colors["accent"], colors["accent2"], light_taskbar()) if self.settings.get("live_icon") else None
        if look != self._drawn:
            self._drawn = look
            self.tray.setIcon(ring_icon(*look) if look else self._plain)

    def context(self):
        return {"monitor": self.monitor, "pulse": self.live}

    def area(self, command: str):
        if self.anchor is not None:  # the bar piece that was clicked
            screen = QGuiApplication.screenAt(self.anchor.center()) or QGuiApplication.primaryScreen()
            return place(self.anchor, screen.availableGeometry())
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        free = screen.availableGeometry()
        if command == "here":  # for a bar or another program that has its own button
            return place(QRect(QCursor.pos(), QCursor.pos()), free)
        icon = self.tray.geometry() if self.tray else QRect()
        if icon.isValid() and screen.geometry().contains(icon.center()):
            return place(icon, free)
        corner = free.bottomRight()
        return place(QRect(corner, corner), free)

    def opened(self) -> None:
        self.theme.follow_wallpaper()
        self.monitor.run(True)

    def _close(self) -> None:
        self.monitor.run(False)
        self.closed()

    def stop(self) -> None:
        self._clock.stop()
        self.monitor.stop()
        super().stop()


def main() -> int:
    return run(Vitalium, HERE)
