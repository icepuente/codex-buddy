"""The install tests never touch serial ports or run a real flash command."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from buddy import firmware as fw
from buddy.link import LARGE_METERS, LAYOUT_SUPPORTED, Link
from buddy.monitor import Snapshot


class InstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.device = fw.Device("COM7", "test")
        self.info = "Chip type:          ESP32-C6 (revision v0.2)\nDetected flash size: 16MB"
        self.size = fw.SIZE
        self.verification = "Verification successful (digest matched)."
        self.written = "Hash of data verified."
        self.calls = []
        self.progress = []
        self.enterContext(patch.object(fw, "check_bundle"))
        self.ports = self.enterContext(patch.object(fw, "devices", return_value=[self.device]))
        self.enterContext(patch.object(fw, "run_tool", side_effect=self.tool))

    def tool(self, *args):
        self.assertEqual(args[:4], ("--chip", "esp32c6", "--port", self.device.port))
        action = args[8]
        self.calls.append(action)
        if action == "flash-id":
            return self.info
        if action == "read-flash":
            self.assertEqual(args[9:11], ("0x0", "0x1000000"))
            with args[-1].open("wb") as file:
                file.truncate(self.size)
            return ""
        if action == "verify-flash":
            self.assertEqual(args[-1].stat().st_size, fw.SIZE)
            return self.verification
        self.assertEqual(action, "write-flash")
        self.assertEqual(args[7:], ("hard-reset", "write-flash", "0x0", fw.BUNDLE / fw.FACTORY))
        self.assertEqual(len(list(self.folder.glob("*/backup.bin.sha256"))), 1)
        return self.written

    def install(self):
        return fw.install(self.device, self.folder, self.progress.append)

    def test_backup_before_write(self):
        backup = self.install()
        self.assertEqual(self.calls, ["flash-id", "read-flash", "verify-flash", "write-flash"])
        self.assertEqual(backup.stat().st_size, fw.SIZE)
        self.assertEqual(backup.with_suffix(".bin.sha256").read_text().strip(), fw.digest(backup))
        self.assertEqual(len(self.progress), 4)

    def test_unsupported_chip_size_or_secure_mode(self):
        for info in (self.info.replace("C6", "S3"), self.info.replace("16MB", "8MB"),
                     self.info + " Secure Download Mode", ""):
            self.info = info
            with self.assertRaises(fw.InstallError):
                self.install()
        self.assertEqual(self.calls, ["flash-id"] * 4)

    def test_failed_or_short_backup_stops_before_write(self):
        self.size = 10
        with self.assertRaises(fw.InstallError):
            self.install()
        self.size = fw.SIZE
        self.verification = "Verification failed."
        with self.assertRaises(fw.InstallError):
            self.install()
        self.assertNotIn("write-flash", self.calls)
        self.assertFalse(list(self.folder.glob("*/backup.bin")))

    def test_same_port_different_board_cannot_write(self):
        self.ports.side_effect = [[self.device]] * 3 + [[fw.Device("COM7", "other")]] * 25
        with patch("buddy.firmware.time.sleep"), self.assertRaises(fw.InstallError):
            self.install()
        self.assertEqual(self.calls, ["flash-id", "read-flash", "verify-flash"])

    def test_unverified_write_is_failure_and_keeps_backup(self):
        self.written = "Could not verify"
        with self.assertRaises(fw.InstallError):
            self.install()
        self.assertEqual(len(list(self.folder.glob("*/backup.bin"))), 1)

    def test_connection_resumes_after_error(self):
        link = Link()
        link.target = "Bluetooth"
        with self.assertRaises(fw.InstallError), link.exclusive():
            self.assertTrue(link._transport.locked())
            raise fw.InstallError("failed")
        self.assertFalse(link._transport.locked())
        self.assertFalse(link._paused.is_set())
        self.assertEqual(link.target, "Bluetooth")


class LayoutTests(unittest.IsolatedAsyncioTestCase):
    async def stream(self, flags):
        link = Link()
        link.snapshot = Snapshot()
        link.large_meters = True
        link.target = "Bluetooth"
        frames = []

        async def send(data):
            frames.append(data[6])
            if len(frames) == 2:
                link.large_meters = False
            if len(frames) == 3 or not flags:
                link.target = ""
            return bytes([79, 75, 99, flags])

        await asyncio.wait_for(link.stream("Bluetooth", send), timeout=2)
        return frames

    async def test_old_firmware_receives_compatible_packet(self):
        self.assertEqual(await self.stream(0), [0])

    async def test_both_layouts_after_capability_reply(self):
        self.assertEqual(await self.stream(LAYOUT_SUPPORTED), [0, LARGE_METERS, 0])
