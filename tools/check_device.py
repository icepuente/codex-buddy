"""Exercise a connected Codex Buddy via the actual transport. No flash writes."""

import argparse
import asyncio
import sys
import time
from pathlib import Path
from dataclasses import replace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from buddy.art import COLORS, STATES
from buddy.link import LAYOUT_SUPPORTED, SERVICE, STATUS, WRITE, describe, packet, usb_frame
from buddy.monitor import demo_snapshot, Quota, Window


def check_usb(port, directory):
    import serial

    directory.mkdir(parents=True, exist_ok=True)
    conn = serial.Serial(port=None, baudrate=115200, timeout=3, write_timeout=2)
    conn.dtr, conn.rts = False, False
    conn.port = port
    with conn:

        def query(line):
            conn.write(line + b"\n")
            return conn.readline().strip()

        def capture(name):
            from PySide6.QtGui import QImage, QColor
            from PySide6.QtCore import Qt

            assert query(b"SNAP") == b"FRAME:160x160"
            data = conn.read(160 * 160)
            assert len(data) == 25600 and max(data) < len(COLORS) and len(set(data)) >= 5
            image = QImage(data, 160, 160, 160, QImage.Format_Indexed8)
            image.setColorTable([QColor("#" + v).rgb() for v in COLORS])
            assert image.scaled(480, 480, Qt.IgnoreAspectRatio, Qt.FastTransformation).save(
                str(directory / (name + ".png"))
            )
            return data

        time.sleep(0.25)
        conn.reset_input_buffer()
        info = query(b"INFO")
        print(info)
        assert info.startswith(b"BUDDY:1 panel=1 power=1 touch=1 ble=1")
        if b"page=1" in info:
            query(b"PAGE")
        for state in STATES:
            now = time.time()
            data = packet(replace(demo_snapshot(now), state=state), now, 0)
            response = query(usb_frame(data).strip())
            assert response.startswith(b"OK:"), response
            time.sleep(0.16)
            capture(state)
        print("USB response", response)
        assert query(b"PAGE") == b"PAGE:1"
        time.sleep(0.2)
        capture("usage")
        # Exercise all supported account layouts without needing other accounts.
        now = time.time()
        short = Window(75, int(now + 9000))
        week = Window(25, int(now + 302400))
        for name, slots in (("5h", (short, None)), ("weekly", (None, week)), ("dual", (short, week))):
            snap = replace(demo_snapshot(now, "shell"), quota=Quota(*slots, now))
            assert query(usb_frame(packet(snap, now, 0, True)).strip()).startswith(b"OK:")
            time.sleep(0.2)
            capture(name)
        assert query(b"PAGE") == b"PAGE:0"
        # With both limits active, the full-width top bar starts at (14,93).
        for expanded in (False, True):
            reply = query(usb_frame(packet(snap, now, 0, expanded)).strip())
            assert reply.startswith(b"OK:") and bytes.fromhex(reply[3:].decode())[1] & LAYOUT_SUPPORTED
            time.sleep(0.25)
            data = capture("large-meters" if expanded else "large-buddy")
            assert (data[93 * 160 + 15] == 10) == expanded
        print(query(b"INFO"))


async def check_ble():
    from bleak import BleakClient, BleakScanner

    device = await BleakScanner.find_device_by_filter(
        lambda d, ad: SERVICE in ad.service_uuids, timeout=10
    )
    if not device:
        raise RuntimeError("No Codex Buddy advertisement")
    async with BleakClient(device, timeout=12) as client:
        for state in ("think", "patch", "done"):
            now = time.time()
            data = packet(replace(demo_snapshot(now), state=state), now, 0)
            await client.write_gatt_char(WRITE, data, response=True)
            print("BLE", state, describe(await client.read_gatt_char(STATUS)))
            await asyncio.sleep(0.8)


if __name__ == "__main__":
    opts = argparse.ArgumentParser()
    opts.add_argument("target", help="COM port or ble")
    opts.add_argument("--out", type=Path, default=Path("build/screens"))
    args = opts.parse_args()
    if args.target == "ble":
        asyncio.run(check_ble())
    else:
        check_usb(args.target, args.out)
