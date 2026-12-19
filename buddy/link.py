"""Codex Buddy wire format, USB and BLE transports."""

from __future__ import annotations

import asyncio
import queue
import struct
import threading
import time
from contextlib import contextmanager

from .art import FRAME_MS, FRAMES, STATES

SERVICE = "d7044110-3fc7-441b-9a5c-e2b3633ad517"
WRITE = "d7044111" + SERVICE[8:]
STATUS = "d7044112" + SERVICE[8:]
WIRE = struct.Struct("<2s6B3I")
LAYOUT_SUPPORTED = 4
LARGE_METERS = 4


def phase():
    return int(time.monotonic() * 1000 / FRAME_MS) % FRAMES


def packet(snapshot, now, step, large_meters=False):
    quota = snapshot.quota.current(now)

    def percent(w):
        return min(100, int(w.used + 0.5)) if w else 255

    def remaining(w):
        return max(0, min(0xFFFFFFFF, int(w.reset - now))) if w else 0

    local = time.localtime(now)
    clock = local.tm_hour * 3600 + local.tm_min * 60 + local.tm_sec
    flags = int(snapshot.demo) | (2 if quota.at and now - quota.at > 1800 else 0)
    if large_meters:
        flags |= LARGE_METERS
    return WIRE.pack(
        b"CB",
        1,
        STATES.index(snapshot.state),
        percent(quota.short),
        percent(quota.week),
        flags,
        step,
        clock,
        remaining(quota.short),
        remaining(quota.week),
    )


def usb_frame(data):
    return b"CB:" + data.hex().encode() + b"\n"


def describe(reply):
    if len(reply) != 4 or reply[:2] != b"OK":
        raise ValueError("No compatible Codex Buddy reply")
    battery, flags = reply[2:]
    power = "Charging" if flags & 1 else ("USB" if flags & 2 else "Battery")
    return f"{power} · {battery}%" if battery <= 100 else power


class Link(threading.Thread):
    """Owns serial and WinRT resources in a worker. Only the newest state matters."""

    def __init__(self):
        super().__init__(daemon=True, name="buddy-link")
        self.target = ""
        self.snapshot = None
        self.large_meters = False
        self.messages = queue.SimpleQueue()
        self.stopping = threading.Event()
        self._paused = threading.Event()
        self._transport = threading.Lock()

    @contextmanager
    def exclusive(self):
        """Let the installer own USB while keeping the saved connection intact."""
        self._paused.set()
        try:
            if not self._transport.acquire(timeout=25):
                raise TimeoutError("Could not release the display. Disconnect it and retry.")
            try:
                yield
            finally:
                self._transport.release()
        finally:
            self._paused.clear()

    def run(self):
        asyncio.run(self.serve())

    async def serve(self):
        while not self.stopping.is_set():
            target = self.target
            if not target or self.snapshot is None or self._paused.is_set():
                await asyncio.sleep(0.2)
                continue
            if not self._transport.acquire(blocking=False):
                await asyncio.sleep(0.2)
                continue
            try:
                if self._paused.is_set():
                    continue
                self.messages.put("Connecting…")
                if target == "Bluetooth":
                    from bleak import BleakClient, BleakScanner

                    device = await BleakScanner.find_device_by_filter(
                        lambda dev, ad: SERVICE in ad.service_uuids, timeout=6
                    )
                    if device is None:
                        raise ConnectionError("Buddy not found")
                    if self.target != target or self.stopping.is_set() or self._paused.is_set():
                        continue
                    async with BleakClient(device, timeout=10) as client:

                        async def send(data):
                            await client.write_gatt_char(WRITE, data, response=True)
                            return await client.read_gatt_char(STATUS)

                        await self.stream(target, send)
                else:
                    import serial

                    port = serial.Serial(port=None, baudrate=115200, timeout=0.35, write_timeout=1)
                    port.dtr, port.rts = False, False
                    port.port = target
                    with port:

                        async def send(data):
                            port.reset_input_buffer()
                            port.write(usb_frame(data))
                            reply = port.readline(96).strip()
                            if not reply.startswith(b"OK:"):
                                raise ConnectionError("No USB reply")
                            return b"OK" + bytes.fromhex(reply[3:].decode("ascii"))

                        await self.stream(target, send)
            except Exception as e:
                if target == self.target:
                    self.messages.put(
                        (str(e).splitlines() or ["Device unavailable"])[0][:80] + " · Retrying"
                    )
                for _ in range(20):
                    if target != self.target or self.stopping.is_set() or self._paused.is_set():
                        break
                    await asyncio.sleep(0.2)
            finally:
                self._transport.release()

    async def stream(self, target, send):
        previous = None
        sent = 0
        # Probe each new connection with a frame accepted by firmware 1.0.
        layouts = False
        while self.target == target and not self.stopping.is_set() and not self._paused.is_set():
            current = self.snapshot
            expanded = layouts and self.large_meters
            key = (current.state, current.demo, current.quota.short, current.quota.week, expanded)
            if key != previous or time.monotonic() - sent >= 10:
                data = packet(current, time.time(), phase(), expanded)
                reply = await asyncio.wait_for(send(data), timeout=5)
                power = describe(reply)
                layouts = bool(reply[3] & LAYOUT_SUPPORTED)
                note = " · Update firmware for layouts" if self.large_meters and not layouts else ""
                self.messages.put(f"Connected · {power}{note}")
                sent, previous = time.monotonic(), key
            await asyncio.sleep(0.15)
