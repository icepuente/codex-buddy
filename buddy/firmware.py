"""Offline installer for the native USB port of the Waveshare C6 2.16."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from serial.tools import list_ports

BOARD = "Waveshare ESP32-C6-Touch-AMOLED-2.16"
SIZE = 16 * 1024 * 1024
FIRMWARE = "v1.0.0"
FACTORY = "CodexBuddy-C6-2.16-factory.bin"
TOOL = "esptool.exe"
LICENSE = "esptool-LICENSE.txt"
HASHES = {
    FACTORY: "e528a27a0ecc490d41dc1483601db3954315b3013e1f92f825566fa754f4d695",
    TOOL: "a98579b64ff42147e43dabfdcdc17fe9ae697d78af0eed129cf8bc016ac31916",
    LICENSE: "edaef632cbb643e4e7a221717a6c441a4c1a7c918e6e4d56debc3d8739b233f6",
}
BUNDLE = Path(__file__).resolve().parents[1] / (
    "installer" if getattr(sys, "frozen", False) else "build/installer"
)


class InstallError(Exception):
    """A failure that can be shown directly to the user."""


@dataclass(frozen=True)
class Device:
    port: str
    serial: str


def devices():
    # USB Serial/JTAG is common to several Espressif chips. Check the silicon
    # and flash capacity separately, and ask the user to confirm the panel.
    return [
        Device(p.device, p.serial_number)
        for p in sorted(list_ports.comports())
        if (p.vid, p.pid) == (0x303A, 0x1001) and p.serial_number
    ]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check_bundle():
    for name, expected in HASHES.items():
        path = BUNDLE / name
        if not path.is_file() or digest(path) != expected:
            raise InstallError(
                f"Missing or damaged installer file ({name}). Download a fresh copy of CodexBuddy.exe."
            )


def run_tool(*args):
    # esptool is an independent frozen executable. Never search PATH, invoke
    # a shell, or let inherited esptool settings override the flash parameters.
    env = {k: v for k, v in os.environ.items() if not k.startswith("ESPTOOL_")}
    env.update(PYINSTALLER_RESET_ENVIRONMENT="1", NO_COLOR="1", PYTHONUTF8="1")
    try:
        result = subprocess.run(
            [str(BUNDLE / TOOL), *map(str, args)],
            cwd=BUNDLE,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=600,
        )
    except subprocess.TimeoutExpired as e:
        raise InstallError("The board stopped responding. Check the USB cable and retry.") from e
    output = result.stdout.decode("utf-8", errors="replace")
    if result.returncode:
        last = next((s.strip() for s in reversed(output.splitlines()) if s.strip()), "")
        raise InstallError(last[:240] or "esptool failed. Close other serial tools and retry.")
    return output


def check_installer():
    """Offline packaging smoke test. No COM port is opened."""
    check_bundle()
    info = run_tool("--chip", "esp32c6", "image-info", BUNDLE / FACTORY)
    if "ESP32-C6 Image Header" not in info or "16MB" not in info:
        raise InstallError("The bundled image is not the expected ESP32-C6 image.")


def command(device, action, *args):
    # A reset can briefly remove the COM port. Refuse a different device
    # even if Windows reuses its port number between backup and installation.
    for _ in range(25):
        if device in devices():
            break
        time.sleep(0.2)
    else:
        raise InstallError("The selected board disconnected or changed. Check USB and refresh.")
    return run_tool(
        "--chip", "esp32c6", "--port", device.port, "--baud", "921600",
        "--after", "hard-reset" if action == "write-flash" else "no-reset",
        action, *args,
    )


def install(device, folder, report):
    """Save a private, independently verified full dump before any write."""
    report("Checking the installer and board…")
    check_bundle()
    info = command(device, "flash-id")
    if not re.search(r"Chip type:\s+ESP32-C6\b", info) or "Secure Download Mode" in info:
        raise InstallError("Expected an ESP32-C6 in normal download mode.")
    if not re.search(r"Detected flash size:\s+16\s*MB\b", info, re.I):
        raise InstallError("Expected 16 MB of flash. Check the board model.")

    report("Backing up all 16 MiB of flash…")
    folder.mkdir(parents=True, exist_ok=True)
    prefix = time.strftime("%Y%m%d-%H%M%S-") + device.port + "-"
    directory = Path(tempfile.mkdtemp(prefix=prefix, dir=folder))
    pending = directory / "backup.partial"
    backup = directory / "backup.bin"
    command(device, "read-flash", "0x0", hex(SIZE), pending)
    if not pending.is_file() or pending.stat().st_size != SIZE:
        raise InstallError("Incomplete backup. Check free disk space and the USB cable.")

    report("Verifying the backup against the board…")
    result = command(device, "verify-flash", "0x0", pending)
    if "Verification successful" not in result:
        raise InstallError("Could not verify the full backup. The firmware was left unchanged.")
    pending.rename(backup)
    checksum = digest(backup)
    (directory / "backup.bin.sha256").write_text(checksum + "\n", encoding="ascii")

    report("Writing and verifying Codex Buddy…")
    result = command(device, "write-flash", "0x0", BUNDLE / FACTORY)
    if "Hash of data verified." not in result:
        raise InstallError("Could not confirm the firmware write. Keep the backup and retry.")
    return backup
