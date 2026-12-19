"""Foreground app detection, including the selected Codex CLI tab on Windows."""

import os
import re
import time
from pathlib import PureWindowsPath

TERMINALS = {
    "windowsterminal.exe",
    "windowsterminalpreview.exe",
    "conhost.exe",
    "openconsole.exe",
    "wezterm-gui.exe",
    "alacritty.exe",
    "mintty.exe",
    "conemu64.exe",
    "conemu.exe",
    "hyper.exe",
    "tabby.exe",
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "wsl.exe",
}


def codex_title(title):
    """Recognize an explicit Codex tab label, including WSL and named tabs."""
    return bool(re.search(r"(?<![\w./\\-])codex(?:\.exe)?(?![\w./\\-])", title, re.I))


def same_console(hwnd, title, console_hwnd, console_title):
    # A legacy console has a real HWND. Windows Terminal exposes a separate
    # hidden HWND for each pseudoconsole, so use the active tab title there.
    if hwnd and hwnd == console_hwnd:
        return True
    key = title.strip().casefold().removeprefix("administrator: ")
    if key in {
        "",
        "windows terminal",
        "command prompt",
        "powershell",
        "windows powershell",
        "cmd",
        "pwsh",
    }:
        return False
    return key == console_title.strip().casefold()


def is_codex(path):
    exe = PureWindowsPath(path)
    name = exe.name.casefold()
    if name == "codex.exe":
        return True
    # Current desktop builds use ChatGPT.exe inside the OpenAI.Codex package.
    return name in {"chatgpt.exe", "chatgpt-desktop.exe"} and any(
        p.casefold().startswith("openai.codex_") for p in exe.parts[:-1]
    )


if os.name == "nt":
    import ctypes as ct
    from ctypes import wintypes as wt

    user = ct.WinDLL("user32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    user.GetForegroundWindow.argtypes = []
    user.GetForegroundWindow.restype = wt.HWND
    user.GetWindowThreadProcessId.argtypes = [wt.HWND, ct.POINTER(wt.DWORD)]
    user.GetWindowThreadProcessId.restype = wt.DWORD
    kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    kernel.OpenProcess.restype = wt.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)]
    kernel.QueryFullProcessImageNameW.restype = wt.BOOL
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    kernel.CloseHandle.restype = wt.BOOL
    user.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ct.c_int]
    user.GetWindowTextW.restype = ct.c_int
    kernel.GetConsoleWindow.argtypes = []
    kernel.GetConsoleWindow.restype = wt.HWND
    kernel.GetConsoleTitleW.argtypes = [wt.LPWSTR, wt.DWORD]
    kernel.GetConsoleTitleW.restype = wt.DWORD
    kernel.AttachConsole.argtypes = [wt.DWORD]
    kernel.AttachConsole.restype = wt.BOOL
    kernel.FreeConsole.argtypes = []
    kernel.FreeConsole.restype = wt.BOOL

    class ProcessEntry(ct.Structure):
        _fields_ = [
            ("size", wt.DWORD),
            ("usage", wt.DWORD),
            ("pid", wt.DWORD),
            ("heap", ct.c_size_t),
            ("module", wt.DWORD),
            ("threads", wt.DWORD),
            ("parent", wt.DWORD),
            ("priority", wt.LONG),
            ("flags", wt.DWORD),
            ("exe", wt.WCHAR * 260),
        ]

    kernel.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = wt.HANDLE
    for fn in (kernel.Process32FirstW, kernel.Process32NextW):
        fn.argtypes = [wt.HANDLE, ct.POINTER(ProcessEntry)]
        fn.restype = wt.BOOL

    def cli_pids():
        snap = kernel.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
        if snap == ct.c_void_p(-1).value:
            return []
        found = []
        try:
            entry = ProcessEntry()
            entry.size = ct.sizeof(entry)
            more = kernel.Process32FirstW(snap, ct.byref(entry))
            while more:
                if entry.exe.casefold() == "codex.exe":
                    found.append(entry.pid)
                more = kernel.Process32NextW(snap, ct.byref(entry))
        finally:
            kernel.CloseHandle(snap)
        return found

    def console_matches(pid, hwnd, title):
        # Never detach a source-run Python process from its launching console.
        # Only read the console's title and HWND. No terminal buffer or input.
        if kernel.GetConsoleWindow() or not kernel.AttachConsole(pid):
            return False
        try:
            text = ct.create_unicode_buffer(2048)
            kernel.GetConsoleTitleW(text, len(text))
            return same_console(hwnd, title, kernel.GetConsoleWindow(), text.value)
        finally:
            kernel.FreeConsole()

    last_tab = None
    last_probe = 0.0
    last_match = False

    def terminal_focused(hwnd):
        global last_tab, last_probe, last_match
        title = ct.create_unicode_buffer(2048)
        user.GetWindowTextW(hwnd, title, len(title))
        if codex_title(title.value):
            return True
        # Re-evaluate immediately on tab changes, including in the same window.
        tab = (hwnd, title.value)
        now = time.monotonic()
        if tab != last_tab or now - last_probe > 0.7:
            last_match = any(console_matches(pid, hwnd, title.value) for pid in cli_pids())
            last_probe, last_tab = now, tab
        return last_match

    def window_is_codex(hwnd):
        if not hwnd:
            return False
        pid = wt.DWORD()
        if not user.GetWindowThreadProcessId(hwnd, ct.byref(pid)):
            return False
        handle = kernel.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            n = wt.DWORD(4096)
            path = ct.create_unicode_buffer(n.value)
            if not kernel.QueryFullProcessImageNameW(handle, 0, path, ct.byref(n)):
                return False
            if is_codex(path.value):
                return True
            if PureWindowsPath(path.value).name.casefold() in TERMINALS:
                return terminal_focused(hwnd)
            return False
        finally:
            kernel.CloseHandle(handle)

    def codex_focused():
        return window_is_codex(user.GetForegroundWindow())
else:

    def codex_focused():
        return False
