"""USB firmware dialog. Only the worker touches flash or waits for the device."""

import os
from pathlib import Path

from PySide6.QtCore import QThread, QTimer, QUrl, Signal, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QProgressBar

from . import firmware
from .widgets import CORAL, MINT, QUIET, WHITE, button, label, panel, row, stack


class InstallWorker(QThread):
    stage = Signal(str)

    def __init__(self, link, device, folder, parent):
        super().__init__(parent)
        self.link, self.device, self.folder = link, device, folder
        self.error = ""
        self.backup = None

    def run(self):
        try:
            with self.link.exclusive():
                self.backup = firmware.install(self.device, self.folder, self.stage.emit)
        except Exception as exc:
            self.error = str(exc) or "Installation failed."


class Installer(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.link = parent.link
        self.folder = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Codex Buddy" / "Backups"
        self.worker = None
        self.setWindowTitle("Flash firmware")
        self.setFixedWidth(526)
        self.setObjectName("root")
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        main = stack(self, 15, (23, 21, 23, 20))
        main.addLayout(row(label("Flash firmware", 23, WHITE, True), None,
                           label(f"USB   /   {firmware.FIRMWARE}", 14, MINT, True)))
        card = panel()
        setup = stack(card, 11, (16, 16, 16, 16))
        setup.addWidget(label(firmware.BOARD, 16, WHITE, True))
        help_text = label(
            "Connect the 16 MB C6 with a USB data cable. Close other serial tools. "
            "The ESP32-S3 model is incompatible.", 14, QUIET
        )
        help_text.setWordWrap(True)
        setup.addWidget(help_text)
        self.ports = QComboBox()
        self.rescan = button("Refresh", self.refresh)
        setup.addLayout(row(self.ports, self.rescan))
        self.ports.setMinimumWidth(316)
        self.confirm = QCheckBox("I checked the board model and want to replace its firmware.")
        self.confirm.setCursor(Qt.PointingHandCursor)
        setup.addWidget(self.confirm)
        main.addWidget(card)
        self.status = label("Ready to install", 18, WHITE, True)
        self.status.setWordWrap(True)
        main.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setFixedHeight(18)
        self.progress.setRange(0, 5)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setStyleSheet(
            "QProgressBar {background:#26364b;border:0;border-radius:6px;}"
            "QProgressBar::chunk {background:#65edc2;border-radius:6px;}"
        )
        main.addWidget(self.progress)
        self.note = label("", 14, QUIET)
        self.note.setWordWrap(True)
        self.note.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.note.setMinimumHeight(48)
        main.addWidget(self.note)
        self.open_folder = button("Backups", self.show_backups)
        self.open_folder.setToolTip(str(self.folder))
        self.open_folder.setEnabled(self.folder.is_dir())
        self.cancel = button("Cancel", self.reject)
        self.start = button("Back up and install", self.begin, True)
        main.addLayout(row(self.open_folder, None, self.cancel, self.start))
        for btn in (self.start, self.rescan, self.open_folder, self.cancel):
            btn.setAutoDefault(False)
        self.ports.currentIndexChanged.connect(self.port_changed)
        self.confirm.toggled.connect(self.enable_install)
        self.refresh()
        self.clock = QTimer(self)
        self.clock.timeout.connect(self.tick)

    def refresh(self):
        self.ports.clear()
        for device in firmware.devices():
            self.ports.addItem(f"{device.port}   ·   Espressif USB", device)
            if device.port == self.link.target:
                self.ports.setCurrentIndex(self.ports.count() - 1)
        if not self.ports.count():
            self.ports.addItem("No Espressif USB board found", None)
        self.port_changed()

    def port_changed(self):
        self.confirm.setChecked(False)
        found = self.ports.currentData() is not None
        self.confirm.setEnabled(found)
        self.status.setText("Ready to install" if found else "Waiting for a USB board")
        self.note.setText(
            "The app saves and verifies a private 16 MiB backup before writing the bundled "
            "firmware. Keep the board connected until installation finishes."
            if found else "Plug in the board and click Refresh. Bluetooth cannot flash firmware."
        )
        self.enable_install()

    def enable_install(self):
        self.start.setEnabled(self.confirm.isChecked() and self.ports.currentData() is not None)

    def begin(self):
        if self.worker is not None or not self.start.isEnabled():
            return
        for widget in (self.ports, self.confirm, self.start, self.rescan, self.cancel, self.open_folder):
            widget.setEnabled(False)
        self.worker = InstallWorker(self.link, self.ports.currentData(), self.folder, self)
        self.worker.stage.connect(self.stage)
        self.worker.finished.connect(self.finished_install)
        self.seconds = 0
        self.status.setText("Pausing the display connection…")
        self.tick()
        self.clock.start(1000)
        self.worker.start()

    def stage(self, message):
        self.progress.setValue(self.progress.value() + 1)
        self.status.setText(message)

    def tick(self):
        self.note.setText(
            f"{self.seconds // 60}:{self.seconds % 60:02} elapsed    ·    Keep the board connected.\n"
            "A full backup can take several minutes."
        )
        self.seconds += 1

    def finished_install(self):
        self.clock.stop()
        self.cancel.setEnabled(True)
        self.cancel.setText("Close")
        self.start.hide()
        self.open_folder.setEnabled(self.folder.is_dir())
        if self.worker.error:
            self.status.setStyleSheet("color:" + CORAL)
            self.status.setText("Installation stopped")
            self.note.setText(self.worker.error + "\nCheck USB and reopen Flash firmware to retry.")
        else:
            self.progress.setValue(self.progress.maximum())
            self.status.setStyleSheet("color:" + MINT)
            self.status.setText("Firmware verified")
            self.note.setText(
                "The display is restarting. Connect over USB or Bluetooth from the dashboard. "
                "Keep your backup private."
            )
            self.open_folder.setToolTip(str(self.worker.backup))
        self.adjustSize()

    def show_backups(self):
        backup = self.worker.backup if self.worker else None
        path = backup.parent if backup else self.folder
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def reject(self):
        if not self.worker or not self.worker.isRunning():
            super().reject()
