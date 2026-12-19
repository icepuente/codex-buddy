"""Windows desktop client. Filesystem and device work stay off the UI thread."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QTimer, QThread, Signal, QPoint
from PySide6.QtGui import QIcon, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QHeaderView,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from .art import LABELS, FRAME_MS, STATES
from .focus import codex_focused
from .installer import Installer
from .link import Link
from .monitor import Monitor, Snapshot, codex_home, demo_snapshot
from .widgets import (
    MINT,
    SKY,
    QUIET,
    WHITE,
    AMBER,
    CORAL,
    Floating,
    Meter,
    Stage,
    button,
    font,
    label,
    panel,
    relative,
    row,
    sprite,
    stack,
)

CSS = """
QMainWindow, QWidget#root { background: #0c111b; }
QWidget { color: #eaf1fa; }
QFrame#panel { background: #141d2a; border: 1px solid #263346; border-radius: 16px; }
QCheckBox { color: #b4c5dc; spacing: 7px; }
QCheckBox:hover { color: #eaf1fa; }
QCheckBox::indicator { width: 14px; height: 14px; border: 1px solid #617790; border-radius: 4px; background: #192638; }
QCheckBox::indicator:checked { background: #65edc2; border-color: #65edc2; }
QCheckBox::indicator:hover { border-color: #65edc2; }
QPushButton, QComboBox, QLineEdit {
    background: #1d2a3a; border: 1px solid #2e4056; border-radius: 8px;
    min-height: 32px; padding: 0 12px; color: #e1eaf5;
}
QPushButton:hover, QComboBox:hover { background: #29394e; }
QPushButton:disabled { color: #68778b; }
QPushButton#primary { background: #69edc5; border-color: #69edc5; color: #101f21; font-weight: 600; }
QPushButton#primary:hover { background: #90ffda; }
QPushButton#primary:disabled { background:#23433f; color:#93b4b1; border-color:#23433f; }
QComboBox { padding-right: 6px; }
QLineEdit { background: #0f1723; selection-background-color: #28605e; }
QLineEdit:focus { border-color: #55bca7; }
QTableWidget { background: #141d2a; border: none; outline: none; selection-background-color: #21374a; }
QTableWidget::item { border-top: 1px solid #202f42; padding-left: 5px; }
QTableWidget::item:selected { background: #223b50; }
QTableWidget::item:hover { background: #1e2b3d; }
QHeaderView, QHeaderView::section { border: none; background: #141d2a; color: #91a0b7; padding-left: 5px; }
QScrollBar:vertical { background: #141d2a; width: 9px; }
QScrollBar::handle:vertical { background: #37495e; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QComboBox QAbstractItemView, QMenu { background: #1b2534; border: 1px solid #324258; padding: 4px; selection-background-color: #30465b; }
QMenu::item { padding: 7px 22px; }
QMenu::item:selected { background: #30465b; }
QToolTip { color: #eef4fa; background: #1b2b40; border: 1px solid #384b61; padding: 5px; }
"""


def codex_executable():
    cli = shutil.which("codex")
    if cli or os.name != "nt":
        return cli
    # Desktop's bundled CLI is usually not on the user's shell PATH.
    try:
        ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        result = subprocess.run(
            [
                str(ps),
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "(Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1).InstallLocation",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.stdout.strip():
            path = Path(result.stdout.strip()) / "app/resources/codex.exe"
            if path.is_file():
                return str(path)
    except (OSError, KeyError, subprocess.TimeoutExpired):
        pass
    return None


class Reader(QThread):
    changed = Signal(object)

    def __init__(self, home, demo):
        super().__init__()
        self.monitor, self.demo = Monitor(home), demo
        self.last = Snapshot()

    def run(self):
        while not self.isInterruptionRequested():
            try:
                self.last = demo_snapshot(time.time()) if self.demo else self.monitor.scan()
            except OSError as e:
                self.last = Snapshot(warning=f"Cannot access sessions ({e.strerror})")
            self.changed.emit(self.last)
            self.msleep(650)


class Ports(QComboBox):
    def refresh(self):
        from serial.tools import list_ports

        last = self.currentData()
        self.clear()
        self.addItem("Bluetooth", "Bluetooth")
        for port in sorted(list_ports.comports()):
            if port.vid is not None:
                self.addItem(f"USB · {port.device}", port.device)
                self.setItemData(self.count() - 1, port.description, Qt.ToolTipRole)
        if last and self.findData(last) >= 0:
            self.setCurrentIndex(self.findData(last))

    def showPopup(self):
        self.refresh()
        super().showPopup()


class Dashboard(QMainWindow):
    def __init__(self, home, demo=False, target="", capture=False):
        super().__init__()
        self.home, self.demo, self.capture = home, demo, capture
        self.settings = QSettings("CodexBuddy", "Desktop")
        self.setWindowTitle("Codex Buddy")
        self.setWindowIcon(QIcon(sprite("idle", 0)))
        self.resize(946, 746)
        self.setMinimumSize(820, 636)
        self.snapshot = Snapshot()
        self.lastRows = None
        self.visibleRows = []
        self.alerts = {}
        self.link = Link()
        self.reader = Reader(home, demo)
        self.reader.changed.connect(self.refresh)
        self.floating = Floating()
        self.float_enabled = False
        self.floating.dismissed.connect(self.dismiss_float)
        self.floating.dockRequested.connect(self.restore)
        self.tray = None
        self.float_action = None
        self.installer = None
        self.build_ui()
        if not capture and QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = QSystemTrayIcon(self.windowIcon(), self)
            menu = QMenu(self)
            menu.addAction("Show dashboard", self.restore)
            self.float_action = menu.addAction("Show floating buddy", self.toggle_float)
            focused = menu.addAction(self.focus_only.text())
            focused.setCheckable(True)
            focused.setChecked(self.focus_only.isChecked())
            focused.toggled.connect(self.focus_only.setChecked)
            self.focus_only.toggled.connect(focused.setChecked)
            menu.addSeparator()
            menu.addAction("Quit", QApplication.quit)
            self.tray.setContextMenu(menu)
            self.tray.activated.connect(
                lambda reason: self.restore() if reason == QSystemTrayIcon.Trigger else None
            )
            self.tray.show()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.animate)
        self.timer.start(FRAME_MS)
        if not capture:
            self.link.start()
            self.reader.start()
            if not target and not demo:
                target = self.settings.value("target", "")
            if target and self.ports.findData(target) >= 0:
                self.ports.setCurrentIndex(self.ports.findData(target))
                self.connect_device()
        if capture:
            self.refresh(demo_snapshot(time.time(), "patch"))

    def build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        main = stack(root, 16, (24, 18, 24, 20))
        mark = label(">_", 22, MINT, True, True)
        mark.setStyleSheet("color:#6af4c7; background:#16342f; border-radius:10px; padding:5px 8px;")
        self.live = label("Starting…", 13, QUIET)
        self.pin = button("Float buddy", self.toggle_float)
        self.pin.setToolTip("Show a draggable buddy above other windows")
        self.focus_only = QCheckBox("Only while Codex is focused")
        self.focus_only.setToolTip("Show only over Codex Desktop or a focused Codex CLI terminal tab")
        self.focus_only.setCursor(Qt.PointingHandCursor)
        self.focus_only.setChecked(
            not self.capture and self.settings.value("focusOnly", False, type=bool)
        )
        self.focus_only.toggled.connect(self.change_focus_mode)
        main.addLayout(
            row(
                mark,
                label("Codex Buddy", 23, WHITE, True),
                self.live,
                None,
                self.focus_only,
                self.pin,
                gap=13,
            )
        )

        self.top = top = stack(gap=16, horizontal=True)
        left = stack(gap=9)
        self.stage = Stage()
        left.addWidget(self.stage, 1)
        self.mode = QComboBox()
        self.mode.setCursor(Qt.PointingHandCursor)
        self.mode.addItem("Follow Codex" if not self.demo else "Follow demo", "")
        self.mode.addItem("Play all animations", "cycle")
        for k, v in LABELS.items():
            self.mode.addItem("Preview · " + v, k)
        self.mode.currentIndexChanged.connect(self.change_mode)
        self.mode.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        left.addLayout(row(self.mode))
        top.addLayout(left, 4)
        rhs = stack(gap=12)
        usage = panel()
        limits = stack(usage, 5, (20, 13, 20, 13))
        self.freshness = label("", 12, QUIET)
        self.layout_choice = QComboBox()
        self.layout_choice.addItems(["Large meters", "Large buddy"])
        self.layout_choice.setToolTip("Change the dashboard and desk display layout")
        self.layout_choice.setAccessibleName("Display layout")
        self.layout_choice.setCursor(Qt.PointingHandCursor)
        if not self.capture and not self.settings.value("largeMeters", True, type=bool):
            self.layout_choice.setCurrentIndex(1)
        limits.addLayout(row(label("Usage", 18, WHITE, True), self.freshness, None, self.layout_choice))
        self.short = Meter("5-hour window", MINT, 5 * 3600)
        self.week = Meter("Weekly window", SKY, 7 * 86400)
        limits.addWidget(self.short, 1)
        limits.addWidget(self.week, 1)
        self.noquota = label("Waiting for Codex to report usage", 14, QUIET)
        self.noquota.setAlignment(Qt.AlignCenter)
        self.noquota.setWordWrap(True)
        limits.addWidget(self.noquota, 1)
        self.short.hide()
        self.week.hide()
        rhs.addWidget(usage, 1)
        device = panel()
        conn = stack(device, 11, (20, 14, 20, 16))
        self.connection = label("Disconnected", 13, QUIET)
        self.connection.setMinimumWidth(0)
        self.connection.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.connection.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        conn.addLayout(row(label("Desk display", 16, WHITE, True), self.connection))
        self.ports = Ports()
        self.ports.refresh()
        self.ports.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.connectButton = button("Connect", self.connect_device, True)
        self.flash = button("Flash firmware", self.flash_firmware)
        self.flash.setToolTip("Back up and install the bundled firmware over USB")
        conn.addLayout(row(self.ports, self.flash, self.connectButton))
        rhs.addWidget(device)
        top.addLayout(rhs, 5)
        self.change_layout()
        self.layout_choice.currentIndexChanged.connect(self.change_layout)
        main.addLayout(top, 5)

        sessions = panel()
        lower = stack(sessions, 9, (18, 14, 18, 13))
        self.count = label("", 13, QUIET)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText("Search sessions")
        self.search.setMinimumWidth(205)
        self.search.textChanged.connect(self.show_sessions)
        self.copy = button("Copy ID", self.copy_id)
        self.resume = button("Resume", self.resume_session)
        lower.addLayout(
            row(
                label("Sessions", 18, WHITE, True),
                self.count,
                None,
                self.search,
                self.copy,
                self.resume,
            )
        )
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["SESSION", "PROJECT", "STATUS", "TOKENS", "UPDATED"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        head = self.table.horizontalHeader()
        head.setFixedHeight(31)
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        head.setFont(font(11, True))
        head.setSectionResizeMode(0, QHeaderView.Stretch)
        for i, width in enumerate((154, 114, 97, 105), start=1):
            self.table.setColumnWidth(i, width)
        self.table.cellDoubleClicked.connect(self.resume_session)
        self.table.itemSelectionChanged.connect(self.selection)
        self.table.setMinimumHeight(98)
        lower.addWidget(self.table, 1)
        self.empty = label("Waiting for local sessions…", 14, QUIET)
        self.empty.setAlignment(Qt.AlignCenter)
        lower.addWidget(self.empty, 1)
        self.table.hide()
        self.selection()
        main.addWidget(sessions, 4)
        self.hint = label("Watching local Codex sessions", 12, QUIET)
        self.hint.setToolTip(str(self.home / "sessions"))
        main.addLayout(row(self.hint, None, label("Waveshare C6  /  2.16″ AMOLED", 12, QUIET)))

    def change_layout(self):
        expanded = self.layout_choice.currentIndex() == 0
        self.top.setStretch(0, 3 if expanded else 4)
        self.top.setStretch(1, 6 if expanded else 5)
        self.stage.large_meters = self.link.large_meters = expanded
        self.stage.update()
        for meter in (self.short, self.week):
            meter.large_meters = expanded
            meter.setMinimumHeight(118 if expanded else 99)
            meter.update()
        if not self.capture:
            self.settings.setValue("largeMeters", expanded)

    def flash_firmware(self):
        if self.installer:
            return
        self.installer = Installer(self)
        if self.tray:
            self.tray.contextMenu().setEnabled(False)
        try:
            self.installer.exec()
        finally:
            if self.tray:
                self.tray.contextMenu().setEnabled(True)
            self.installer.deleteLater()
            self.installer = None

    def connect_device(self):
        target = "" if self.link.target else self.ports.currentData()
        self.link.target = target
        if not self.demo:
            self.settings.setValue("target", target)
        self.ports.setEnabled(not target)
        self.connectButton.setText("Disconnect" if target else "Connect")
        self.connection.setText("Connecting…" if target else "Disconnected")

    def selection(self):
        enabled = bool(self.table.selectedItems()) and not self.demo
        self.copy.setEnabled(enabled)
        self.resume.setEnabled(enabled)

    def copy_id(self):
        if self.table.currentRow() >= 0 and not self.demo:
            QApplication.clipboard().setText(self.visibleRows[self.table.currentRow()].id)
            self.copy.setText("Copied")
            QTimer.singleShot(1300, lambda: self.copy.setText("Copy ID"))

    def resume_session(self, *_):
        if self.table.currentRow() < 0 or self.demo:
            return
        selected = self.visibleRows[self.table.currentRow()]
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", selected.id):
            return
        cli = codex_executable()
        if not cli:
            QMessageBox.information(
                self,
                "Codex CLI required",
                "Install the Codex CLI or add codex to PATH to resume in a terminal.",
            )
            return
        if not selected.folder or not Path(selected.folder).is_dir():
            QMessageBox.information(
                self, "Project unavailable", "The original project directory is unavailable."
            )
            return
        try:
            subprocess.Popen(
                [cli, "resume", selected.id],
                cwd=selected.folder,
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
                env={**os.environ, "CODEX_HOME": str(self.home)},
            )
        except OSError as exc:
            QMessageBox.warning(self, "Cannot launch Codex", str(exc))

    def show_sessions(self, *_):
        term = self.search.text().casefold().strip()
        rows = [
            s
            for s in self.snapshot.sessions
            if term in f"{s.title} {s.folder} {s.id} {s.model}".casefold()
        ]
        now = time.time()
        signature = [
            (s.id, s.title, s.state, s.tokens, s.folder, relative(s.updated, now)) for s in rows
        ]
        if signature == self.lastRows:
            return
        self.lastRows = signature
        old = self.table.currentRow()
        selected = self.visibleRows[old].id if 0 <= old < len(self.visibleRows) else None
        self.visibleRows = rows
        self.count.setText(str(len(rows)))
        self.table.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        self.empty.setText(
            "No matching sessions" if term else "Start a local Codex conversation to see it here."
        )
        scroll = self.table.verticalScrollBar().value()
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        for index, s in enumerate(rows):
            active = s.state != "idle"
            status = LABELS[s.state] if active else "Idle"
            count = (
                f"{s.tokens / 1e6:.2f}M"
                if s.tokens >= 1000000
                else f"{s.tokens / 1e3:.1f}k"
                if s.tokens >= 1000
                else str(s.tokens or "—")
            )
            color = CORAL if s.state == "error" else AMBER if s.state in ("ask", "limit") else MINT
            for col, text in enumerate(
                (s.title, Path(s.folder).name or "—", status, count, relative(s.updated, now))
            ):
                cell = QTableWidgetItem(text)
                cell.setToolTip(
                    (
                        s.title,
                        s.folder,
                        s.model or status,
                        f"{s.tokens:,} reported tokens",
                        time.ctime(s.updated),
                    )[col]
                )
                cell.setForeground(
                    QColor(WHITE if col == 0 else color if col == 2 and active else QUIET)
                )
                self.table.setItem(index, col, cell)
            if s.id == selected:
                self.table.selectRow(index)
        self.table.verticalScrollBar().setValue(scroll)
        self.table.setUpdatesEnabled(True)
        self.selection()

    def change_mode(self, *_):
        self.started = time.monotonic()
        self.refresh(self.snapshot)

    def refresh(self, snapshot):
        self.snapshot = snapshot
        now = time.time()
        mode = self.mode.currentData()
        if mode == "cycle":
            mode = STATES[int((time.monotonic() - self.started) // 3) % len(STATES)]
        state = mode or snapshot.state
        preview = bool(mode or self.demo)
        self.link.snapshot = replace(snapshot, state=state, demo=preview)
        self.stage.state = self.floating.state = state
        self.stage.preview = preview
        self.floating.setToolTip(f"{LABELS[state]} · Double-click to hide · Right-click for dashboard")
        self.live.setText("●  Demo" if self.demo else "●  Live" if snapshot.sessions else "○  Waiting")
        self.live.setStyleSheet("color:" + (AMBER if self.demo else MINT))
        q = snapshot.quota.current(now)
        self.short.update_value(q.short, now)
        self.week.update_value(q.week, now)
        self.noquota.setVisible(not (q.short or q.week))
        self.freshness.setText(
            "Sample data" if self.demo else f"Updated  {relative(q.at, now)}" if q.at else ""
        )
        self.freshness.setStyleSheet("color:" + (AMBER if q.at and now - q.at > 1800 else QUIET))
        self.hint.setText(
            snapshot.warning
            or (
                "Sample sessions and usage"
                if self.demo
                else "Previewing animation with real usage"
                if mode
                else "Watching local Codex sessions"
            )
        )
        self.show_sessions()
        if self.tray:
            self.tray.setToolTip("Codex Buddy · " + LABELS[state])
            if not self.demo:
                for name, w in (("5-hour", q.short), ("Weekly", q.week)):
                    if w and w.used >= 90 and self.alerts.get(name) != w.reset:
                        self.alerts[name] = w.reset
                        self.tray.showMessage("Codex Buddy", f"{name} usage has reached {w.used:g}%.")
                    if w and w.used < 90:
                        self.alerts.pop(name, None)

    def animate(self):
        self.stage.update()
        self.sync_float()
        if self.floating.isVisible():
            self.floating.update()
        while not self.link.messages.empty():
            msg = self.link.messages.get()
            if self.link.target:
                self.connection.setText(msg)
                self.connection.setToolTip(msg)

    def restore(self):
        if self.float_enabled:
            self.dismiss_float()
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def change_focus_mode(self, checked):
        if not self.capture:
            self.settings.setValue("focusOnly", checked)
        self.sync_float()

    def sync_float(self):
        # A focus change temporarily hides the overlay. A double-click disarms it
        # until the user explicitly turns it back on.
        visible = self.float_enabled and (not self.focus_only.isChecked() or codex_focused())
        if self.floating.isVisible() != visible:
            self.floating.setVisible(visible)

    def dismiss_float(self):
        if not self.capture:
            self.settings.setValue("position", self.floating.pos())
        self.float_enabled = False
        self.sync_float()
        self.pin.setText("Float buddy")
        if self.float_action:
            self.float_action.setText("Show floating buddy")

    def toggle_float(self):
        if self.float_enabled:
            self.dismiss_float()
            return
        area = self.screen().availableGeometry()
        default = area.bottomRight() - QPoint(self.floating.width() + 24, self.floating.height() + 24)
        pos = self.settings.value("position", default)
        self.floating.move(pos if QApplication.screenAt(pos) else default)
        self.float_enabled = True
        self.pin.setText("Hide buddy")
        if self.float_action:
            self.float_action.setText("Hide floating buddy")
        if self.tray or self.capture:
            self.hide()
        else:
            self.showMinimized()  # Keep a way back when the system has no tray.
        self.sync_float()

    def shutdown(self):
        self.link.stopping.set()
        self.reader.requestInterruption()
        if self.installer and self.installer.worker:
            self.installer.worker.wait()
        if self.tray:
            self.tray.hide()
        if self.float_enabled and not self.capture:
            self.settings.setValue("position", self.floating.pos())
        self.floating.hide()
        if self.link.is_alive():
            self.link.join(1)
        self.reader.wait()


def main():
    parser = argparse.ArgumentParser(description="Live Codex activity and usage monitor")
    parser.add_argument("--home", type=Path, default=codex_home())
    parser.add_argument("--demo", action="store_true", help="Use synthetic sessions and limits")
    parser.add_argument("--connect", default="", metavar="COM4|Bluetooth")
    parser.add_argument("--float", action="store_true", help="Start directly in floating mode")
    parser.add_argument("--capture", type=Path, help="Save an offline sample dashboard and exit")
    parser.add_argument("--check-installer", action="store_true", help="Verify bundled files offline")
    args = parser.parse_args()
    if args.check_installer:
        from .firmware import check_installer
        check_installer()
        return 0
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Codex Buddy")
    app.setStyle("Fusion")
    app.setStyleSheet(CSS)
    app.setFont(font(14))
    window = Dashboard(args.home, args.demo or bool(args.capture), args.connect, bool(args.capture))
    app.aboutToQuit.connect(window.shutdown)
    if args.capture:
        window.setAttribute(Qt.WA_DontShowOnScreen)
    if args.float and not args.capture:
        window.toggle_float()
    else:
        window.show()
    if args.capture:
        window.mode.setCurrentIndex(window.mode.findData("patch"))
        app.processEvents()
        if not window.grab().save(str(args.capture)):
            raise OSError("Cannot save dashboard capture")
        window.shutdown()
        return 0
    return app.exec()
