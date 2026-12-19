import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from buddy.app import Dashboard, CSS
from buddy.firmware import Device
from buddy.installer import Installer
from buddy.focus import is_codex, codex_title, same_console
from buddy.monitor import Quota, Window, demo_snapshot


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyleSheet(CSS)

    def setUp(self):
        self.window = Dashboard(Path.cwd(), True, capture=True)
        self.window.setAttribute(Qt.WA_DontShowOnScreen)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.shutdown()
        self.window.close()
        self.window.deleteLater()

    def test_layout_changes_both_screens(self):
        w = self.window
        self.assertTrue(w.link.large_meters and w.stage.large_meters)
        wide = w.short.width()
        w.layout_choice.setCurrentIndex(1)
        self.app.processEvents()
        self.assertFalse(w.link.large_meters or w.stage.large_meters)
        self.assertLess(w.short.width(), wide)
        self.assertFalse(w.week.large_meters)

    def test_installer_requires_board_confirmation(self):
        with patch("buddy.firmware.devices", return_value=[]) as devices:
            dialog = Installer(self.window)
            self.assertFalse(dialog.start.isEnabled())
            devices.return_value = [Device("COM7", "a"), Device("COM9", "b")]
            dialog.refresh()
            self.assertFalse(dialog.start.isEnabled())
            dialog.confirm.setChecked(True)
            self.assertTrue(dialog.start.isEnabled())
            dialog.ports.setCurrentIndex(1)
            self.assertFalse(dialog.start.isEnabled())
            dialog.close()

    def test_codex_window_detection(self):
        self.assertTrue(
            is_codex(r"C:\Program Files\WindowsApps\OpenAI.Codex_26.12_x64\app\ChatGPT.exe")
        )
        self.assertTrue(is_codex(r"C:\Apps\Codex.exe"))
        self.assertFalse(is_codex(r"C:\Apps\CodexBuddy.exe"))
        self.assertFalse(is_codex(r"C:\WindowsApps\OpenAI.ChatGPT_123\ChatGPT.exe"))
        self.assertFalse(is_codex(r"C:\Windows\notepad.exe"))

    def test_terminal_tab_focus(self):
        for title in ("Codex", "✦ Codex · myproject", "Administrator: codex.exe — Terminal"):
            self.assertTrue(codex_title(title))
        for title in ("PowerShell", "CodexBuddy.exe", r"C:\code\codex-buddy", "openai_codex"):
            self.assertFalse(codex_title(title))
        self.assertTrue(same_console(77, "cmd", 77, "cmd"))
        self.assertTrue(same_console(10, "Fix tests · app", 42, "Fix tests · app"))
        self.assertFalse(same_console(10, "Other tab", 42, "Fix tests · app"))
        self.assertFalse(same_console(10, "PowerShell", 42, "PowerShell"))

    def test_double_click_hides_and_disarms(self):
        w = self.window
        w.floating.setAttribute(Qt.WA_DontShowOnScreen)
        self.assertEqual(w.floating.width(), 96)
        original = w.link.snapshot
        with patch("buddy.app.codex_focused", return_value=True) as foreground:
            w.focus_only.setChecked(True)
            w.toggle_float()
            self.assertTrue(w.floating.isVisible())
            foreground.return_value = False
            w.animate()
            self.assertFalse(w.floating.isVisible())
            foreground.return_value = True
            w.animate()
            self.assertTrue(w.floating.isVisible())
            QTest.mouseDClick(w.floating, Qt.LeftButton)
            w.animate()
            self.assertFalse(w.floating.isVisible())
            self.assertFalse(w.isVisible())
            self.assertFalse(w.float_enabled)
            self.assertIs(w.link.snapshot, original)

    def test_right_click_restores(self):
        w = self.window
        w.floating.setAttribute(Qt.WA_DontShowOnScreen)
        with patch("buddy.app.codex_focused", return_value=False):
            w.toggle_float()
            self.assertTrue(w.floating.isVisible())
            QTest.mouseClick(w.floating, Qt.RightButton)
            self.assertTrue(w.isVisible())
            self.assertFalse(w.floating.isVisible())

    def test_preview_and_search(self):
        w = self.window
        self.assertEqual(w.table.rowCount(), 3)
        w.search.setText("serial monitor")
        self.assertEqual(w.table.rowCount(), 1)
        w.mode.setCurrentIndex(w.mode.findData("shell"))
        self.assertEqual(w.link.snapshot.state, "shell")
        self.assertTrue(w.link.snapshot.demo)
        w.search.setText("missing")
        self.assertFalse(w.table.isVisible())
        self.assertTrue(w.empty.isVisible())

    def test_five_hour_and_independent_pace(self):
        w = self.window
        now = time.time()
        short = Window(75, int(now + 9000))
        week = Window(25, int(now + 302400))
        for weekly in (None, week):
            w.refresh(replace(w.snapshot, quota=Quota(short, weekly, now)))
            self.app.processEvents()
            self.assertTrue(w.short.isVisible())
            self.assertEqual(w.short.pace, 150)
            self.assertEqual(w.week.isVisible(), bool(weekly))
            self.assertEqual(w.week.pace, 50 if weekly else None)
            self.assertFalse(w.grab().isNull())
        w.refresh(replace(w.snapshot, quota=Quota(Window(20), None, now)))
        self.assertIsNone(w.short.pace)

    def test_live_weekly(self):
        w = self.window
        now = time.time()
        w.demo = False
        w.refresh(
            replace(
                demo_snapshot(now, "read"),
                demo=False,
                quota=Quota(None, Window(33, int(now + 400)), now),
            )
        )
        self.app.processEvents()
        self.assertFalse(w.short.isVisible())
        self.assertTrue(w.week.isVisible())
        self.assertEqual(w.link.snapshot.state, "read")
        self.assertFalse(w.link.snapshot.demo)
        w.table.selectRow(0)
        self.assertTrue(w.resume.isEnabled())
        w.refresh(replace(w.snapshot, quota=Quota()))
        self.assertTrue(w.noquota.isVisible())

    def test_resume_uses_argv(self):
        w = self.window
        w.demo = False
        snap = demo_snapshot(time.time())
        w.refresh(
            replace(snap, sessions=(replace(snap.sessions[0], folder=str(Path.cwd()), id="example"),))
        )
        w.table.selectRow(0)
        with (
            patch("buddy.app.codex_executable", return_value="codex"),
            patch("buddy.app.subprocess.Popen") as run,
        ):
            w.resume_session()
            self.assertEqual(run.call_args.args[0], ["codex", "resume", "example"])
