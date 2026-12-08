"""Tray icon that actually shows on modern desktops.

Qt's ``QSystemTrayIcon`` talks to the legacy XEmbed tray, which GNOME Shell does
not provide (it only shows ``StatusNotifierItem`` items, usually through the
AppIndicator extension). So we publish a StatusNotifierItem over DBus and keep
``QSystemTrayIcon`` as the fallback for desktops with a legacy tray.
"""

from __future__ import annotations

import os
from pathlib import Path

from PyQt6.QtCore import QObject, QPoint, QPointF, QRectF, Qt, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusMessage
from PyQt6.QtGui import QCursor, QColor, QIcon, QPainter, QPixmap, QPolygonF
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from .. import config as cfg

WATCHER_SERVICE = "org.kde.StatusNotifierWatcher"
WATCHER_PATH = "/StatusNotifierWatcher"
WATCHER_IFACE = "org.kde.StatusNotifierWatcher"
ITEM_PATH = "/StatusNotifierItem"
ITEM_IFACE = "org.kde.StatusNotifierItem"
ICON_NAME = "youtube-free"


def app_icon(size: int = 64) -> QIcon:
    """A small drawn icon: no image file to ship, no icon theme to depend on."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    scale = size / 64.0
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#ef4444"))
    radius = 14 * scale
    painter.drawRoundedRect(QRectF(2 * scale, 2 * scale, 60 * scale, 60 * scale), radius, radius)
    painter.setBrush(QColor("#ffffff"))
    painter.drawPolygon(
        QPolygonF(
            [
                QPointF(26 * scale, 19 * scale),
                QPointF(26 * scale, 45 * scale),
                QPointF(47 * scale, 32 * scale),
            ]
        )
    )
    painter.end()
    return QIcon(pixmap)


def icon_file() -> Path:
    """PNG on disk: the AppIndicator host resolves the icon through GIO, and
    GIO happily takes an absolute path, so no icon-theme install is needed."""
    directory = cfg.CACHE_DIR / "icons"
    path = directory / f"{ICON_NAME}.png"
    try:
        if path.exists() and path.stat().st_size > 0:
            return path
        directory.mkdir(parents=True, exist_ok=True)
        pixmap = app_icon(48).pixmap(48, 48)
        if not pixmap.save(str(path), "PNG"):
            return path
    except OSError:
        return path
    return path


class DbusStatusNotifier(QObject):
    """org.kde.StatusNotifierItem published on the session bus.

    The interface is exported from this plain QObject: a PyQt adaptor does not
    export its slots, so a panel calling Activate got "No such interface".
    """

    activated = pyqtSignal()
    menu_requested = pyqtSignal(int, int)

    def __init__(self, title: str, icon_path: Path, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.title = title
        self.icon_path = str(icon_path)
        self.registered = False
        self._service = f"org.kde.StatusNotifierItem-{os.getpid()}-1"

    # ---------------------------------------------------------- SNI properties

    @pyqtProperty(str, constant=True)
    def Category(self) -> str:
        return "ApplicationStatus"

    @pyqtProperty(str, constant=True)
    def Id(self) -> str:
        return ICON_NAME

    @pyqtProperty(str)
    def Title(self) -> str:
        return self.title

    @pyqtProperty(str)
    def Status(self) -> str:
        return "Active" if self.registered else "Passive"

    @pyqtProperty(str)
    def IconName(self) -> str:
        return self.icon_path

    @pyqtProperty(bool, constant=True)
    def ItemIsMenu(self) -> bool:
        return False

    # ------------------------------------------------------------- SNI methods

    @pyqtSlot(int, int)
    def Activate(self, x: int, y: int) -> None:
        self.activated.emit()

    @pyqtSlot(int, int)
    def SecondaryActivate(self, x: int, y: int) -> None:
        self.activated.emit()

    @pyqtSlot(int, int)
    def ContextMenu(self, x: int, y: int) -> None:
        self.menu_requested.emit(x, y)

    @pyqtSlot(int, str)
    def Scroll(self, delta: int, orientation: str) -> None:
        pass

    @pyqtSlot(str)
    def ProvideXdgActivationToken(self, token: str) -> None:
        pass

    # ------------------------------------------------------------- registration

    def register(self) -> bool:
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return False
        probe = QDBusMessage.createMethodCall(
            WATCHER_SERVICE, WATCHER_PATH, "org.freedesktop.DBus.Properties", "Get"
        )
        probe << WATCHER_IFACE << "RegisteredStatusNotifierItems"
        if bus.call(probe).type() != QDBusMessage.MessageType.ReplyMessage:
            return False  # no AppIndicator host: let the Qt fallback try
        if not bus.registerService(self._service):
            return False
        options = (
            QDBusConnection.RegisterOption.ExportAllSlots
            | QDBusConnection.RegisterOption.ExportAllProperties
        )
        if not bus.registerObject(ITEM_PATH, ITEM_IFACE, self, options):
            bus.unregisterService(self._service)
            return False
        call = QDBusMessage.createMethodCall(
            WATCHER_SERVICE, WATCHER_PATH, WATCHER_IFACE, "RegisterStatusNotifierItem"
        )
        call << self._service
        if bus.call(call).type() != QDBusMessage.MessageType.ReplyMessage:
            bus.unregisterObject(ITEM_PATH)
            bus.unregisterService(self._service)
            return False
        self.registered = True
        return True

    def unregister(self) -> None:
        if not self.registered:
            return
        bus = QDBusConnection.sessionBus()
        bus.unregisterObject(ITEM_PATH)
        bus.unregisterService(self._service)
        self.registered = False

    def set_visible(self, visible: bool) -> None:
        if visible and not self.registered:
            self.register()
        elif not visible and self.registered:
            self.unregister()
        if self.registered:
            signal = QDBusMessage.createSignal(ITEM_PATH, ITEM_IFACE, "NewStatus")
            signal << self.Status
            QDBusConnection.sessionBus().send(signal)


class Tray(QObject):
    """One tray icon, backed by whichever mechanism this desktop shows."""

    activated = pyqtSignal()
    show_requested = pyqtSignal()
    quit_requested = pyqtSignal()

    def __init__(self, title: str, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.title = title
        self.kind: str | None = None
        self._dbus: DbusStatusNotifier | None = None
        self._qt: QSystemTrayIcon | None = None
        self._menu: QMenu | None = None

    def start(self) -> bool:
        path = icon_file()
        dbus = DbusStatusNotifier(self.title, path, self)
        dbus.activated.connect(self.activated)
        dbus.menu_requested.connect(self._on_menu_requested)
        if dbus.register():
            self._dbus = dbus
            self.kind = "dbus"
            return True
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        icon = app_icon()
        tray = QSystemTrayIcon(icon, self)
        tray.setToolTip(self.title)
        tray.setContextMenu(self._menu())
        tray.activated.connect(self._on_qt_activated)
        tray.show()
        self._qt = tray
        self.kind = "qt"
        return True

    def _menu(self) -> QMenu:
        if self._menu is None:
            menu = QMenu()
            menu.addAction("Show window").triggered.connect(self.show_requested)
            menu.addSeparator()
            menu.addAction("Quit").triggered.connect(self.quit_requested)
            self._menu = menu
        return self._menu

    def _on_menu_requested(self, x: int, y: int) -> None:
        self._menu().popup(QPoint(x, y) if x >= 0 else QCursor.pos())

    def _on_qt_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.activated.emit()

    def set_visible(self, visible: bool) -> None:
        if self._dbus is not None:
            self._dbus.set_visible(visible)
        if self._qt is not None:
            self._qt.setVisible(visible)

    def show_message(self, body: str) -> None:
        if self._qt is not None:
            self._qt.showMessage(
                self.title, body, QSystemTrayIcon.MessageIcon.Information, 4000
            )

    def close(self) -> None:
        if self._dbus is not None:
            self._dbus.unregister()
        if self._qt is not None:
            self._qt.hide()


def tray_supported() -> bool:
    """True when at least one tray mechanism can put an icon on screen."""
    bus = QDBusConnection.sessionBus()
    if bus.isConnected():
        probe = QDBusMessage.createMethodCall(
            WATCHER_SERVICE, WATCHER_PATH, "org.freedesktop.DBus.Properties", "Get"
        )
        probe << WATCHER_IFACE << "RegisteredStatusNotifierItems"
        if bus.call(probe).type() == QDBusMessage.MessageType.ReplyMessage:
            return True
    return QSystemTrayIcon.isSystemTrayAvailable()
