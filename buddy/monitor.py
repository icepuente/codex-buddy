"""Incrementally interpret local Codex rollouts. No prompts or tool output in snapshots."""

from __future__ import annotations

import json
import math
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()


@dataclass(frozen=True)
class Window:
    used: float
    reset: int = 0

    def pace(self, duration, now):
        """Average spend divided by the even rate, rounded to hundredths of 1×."""
        remaining = self.reset - now
        if not 0 < remaining < duration:
            return None
        return int(self.used * duration / (duration - remaining) + 0.5)


@dataclass(frozen=True)
class Quota:
    short: Window | None = None
    week: Window | None = None
    at: float = 0

    def current(self, now):
        def valid(w):
            return w if w and (not w.reset or w.reset > now) else None

        return Quota(valid(self.short), valid(self.week), self.at)

    @property
    def full(self):
        return any(w and w.used >= 100 for w in (self.short, self.week))


def parse_quota(raw, at):
    if not isinstance(raw, dict) or raw.get("limit_id") not in (None, "codex"):
        return None
    windows = {}
    for key in ("primary", "secondary"):
        slot = raw.get(key)
        if not isinstance(slot, dict):
            continue
        try:
            minutes = int(slot["window_minutes"])
            pct = float(slot["used_percent"])
            reset = int(slot.get("resets_at") or 0)
            if minutes in (300, 10080) and math.isfinite(pct) and pct >= 0 and 0 <= reset < 32503680000:
                windows[minutes] = Window(min(pct, 100), reset)
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
    if windows:
        return Quota(windows.get(300), windows.get(10080), at)
    return None


def tool_state(name, args=""):
    """Match both direct CLI tool names and Codex Desktop's nested exec calls."""
    name = str(name).lower()
    sample = str(args)[:2500].lower()
    if "request_user_input" in name or "approval" in name:
        return "ask"
    if any(w in name for w in ("agent", "collab")):
        return "agent"
    if "compact" in name:
        return "compact"
    if "web" in name or "web__run" in sample or "image_query" in sample:
        return "web"
    if "patch" in name or re.search(
        r"apply_patch|\*\*\* (add|update) file|set-content\b|write_text\(", sample
    ):
        return "patch"
    if re.search(
        r"\b(pytest|unittest|ctest|vitest|npm test|cargo test|go test|pio run|cmake --build)\b", sample
    ):
        return "test"
    if "search" in name or re.search(r"\b(rg|grep|findstr|select-string|glob)\b", sample):
        return "search"
    if "read" in name or re.search(
        r"\b(get-content|get-childitem|cat|head|tail|ls|read_text)\b", sample
    ):
        return "read"
    if name in ("wait", "wait_agent"):
        return "think"
    return "shell"


@dataclass(frozen=True)
class Session:
    id: str
    title: str
    folder: str
    updated: float
    tokens: int
    state: str
    model: str = ""


@dataclass(frozen=True)
class Snapshot:
    state: str = "idle"
    quota: Quota = Quota()
    sessions: tuple[Session, ...] = ()
    focus: str = ""
    demo: bool = False
    warning: str = ""


@dataclass
class Rollout:
    id: str = ""
    folder: str = ""
    model: str = ""
    child: bool = False
    account: str = ""
    updated: float = 0
    tokens: int = 0
    quota: Quota = Quota()
    state: str = "idle"
    changed: float = 0
    busy: bool = False
    async_question: bool = False
    calls: dict = field(default_factory=dict)
    offset: int = 0
    signature: tuple = ()

    def mark(self, state, at):
        self.async_question = False
        self.state, self.changed = state, at
        self.busy = state not in ("idle", "done", "stopped", "error", "limit")

    def status(self, now):
        age = now - self.changed
        if age > {"ask": 600, "done": 12, "stopped": 8, "error": 30, "limit": 60}.get(self.state, 180):
            return "idle"
        if (
            self.busy
            and not self.calls
            and (self.async_question or self.state not in ("think", "ask"))
            and age > 4
        ):
            return "think"
        return self.state

    def event(self, row):
        t = row.get("type")
        p = row.get("payload")
        if not isinstance(p, dict):
            return
        if t == "session_meta":
            self.id = str(p.get("id") or p.get("session_id") or self.id)
            self.folder = str(p.get("cwd") or "")
            self.account = str(p.get("creator_account_id") or "")
            self.child = isinstance(p.get("source"), dict) and "subagent" in p["source"]
            return
        if t == "turn_context":
            self.model = str(p.get("model") or "")
            return
        kind = p.get("type")
        at = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
        self.updated = max(self.updated, at)
        if t == "event_msg":
            if kind == "token_count":
                q = parse_quota(p.get("rate_limits"), at)
                if q and at >= self.quota.at:
                    self.quota = q
                usage = (p.get("info") or {}).get("total_token_usage") or {}
                self.tokens = int(usage.get("total_tokens") or self.tokens)
            elif kind in ("task_started", "turn_started", "user_message"):
                self.calls.clear()
                self.mark("think", at)
            elif kind in ("task_complete", "turn_completed", "turn_aborted", "error", "turn_failed"):
                self.calls.clear()
                if kind in ("error", "turn_failed"):
                    self.mark(
                        "limit" if re.search("rate.limit|usage.limit|quota", str(p), re.I) else "error",
                        at,
                    )
                elif kind == "turn_aborted":
                    self.mark("stopped", at)
                elif self.state not in ("error", "limit"):
                    self.mark("done", at)
            elif kind in (
                "exec_approval_request",
                "apply_patch_approval_request",
                "request_user_input",
            ):
                self.mark("ask", at)
            elif kind == "item_completed":
                item = p.get("item") or {}
                it = item.get("type")
                if it == "CommandExecution":
                    self.mark(tool_state("exec", item.get("command", "")), at)
                elif it in (
                    "FileChange",
                    "WebSearch",
                    "SubAgentActivity",
                    "ContextCompaction",
                    "ImageView",
                ):
                    self.mark(
                        {
                            "FileChange": "patch",
                            "WebSearch": "web",
                            "SubAgentActivity": "agent",
                            "ContextCompaction": "compact",
                            "ImageView": "read",
                        }[it],
                        at,
                    )
            elif kind in ("context_compacted", "context_compaction"):
                self.mark("compact", at)
        elif t == "compacted":
            self.mark("compact", at)
        elif t == "response_item":
            if kind in ("function_call", "custom_tool_call"):
                state = tool_state(p.get("name"), p.get("arguments") or p.get("input"))
                self.calls[p.get("call_id")] = state
                self.mark(state, at)
            elif kind in ("custom_tool_call_output", "function_call_output"):
                previous = self.calls.pop(p.get("call_id"), None)
                if self.calls:
                    self.mark(next(reversed(self.calls.values())), at)
                elif previous and self.state == previous:
                    # Hold short operations long enough for a full animation.
                    quick_question = previous == "ask" and at - self.changed < 1
                    self.mark(previous if previous != "ask" or quick_question else "think", at)
                    self.async_question = quick_question
            elif kind in ("web_search_call", "compaction"):
                self.mark("web" if kind == "web_search_call" else "compact", at)
            elif kind == "reasoning" or (
                kind in ("message", "agent_message") and p.get("role") == "assistant"
            ):
                if not self.calls and (
                    not self.busy or self.state == "think" or at - self.changed >= 2.5
                ):
                    self.mark("think" if kind == "reasoning" else "write", at)

    def read(self, path, stat):
        """Bound initial I/O for huge transcripts and retry incomplete final lines."""
        with path.open("rb") as f:
            if not self.offset:
                self.consume(f.readline(2**20))
                self.offset = f.tell() if f.tell() < stat.st_size else 0
            f.seek(self.offset)
            if stat.st_size - self.offset > 3 * 1024**2:
                f.seek(-3 * 1024**2, 2)
                f.readline()
            while line := f.readline():
                if not line.endswith(b"\n"):
                    break
                self.consume(line)
                self.offset = f.tell()
        self.signature = (stat.st_mtime_ns, stat.st_size)

    def consume(self, line):
        try:
            self.event(json.loads(line))
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError, OSError):
            pass  # malformed or newer event variant


class Monitor:
    def __init__(self, home):
        self.home = Path(home)
        self.files = {}
        self.titles = {}
        self.index_sig = None
        self.next_scan = 0

    def scan(self, now=None):
        now = time.time() if now is None else now
        index = self.home / "session_index.jsonl"
        root = self.home / "sessions"
        if now >= self.next_scan:
            self.next_scan = now + 3
            paths = set(root.rglob("rollout-*.jsonl"))
            self.files = {p: self.files.get(p) or Rollout() for p in paths}
            if index.is_file() and (sig := index.stat().st_mtime_ns) != self.index_sig:
                with index.open("rb") as f:
                    for line in f:
                        try:
                            entry = json.loads(line)
                            if entry.get("thread_name"):
                                self.titles[entry["id"]] = str(entry["thread_name"])
                        except (ValueError, KeyError, AttributeError, TypeError):
                            pass
                self.index_sig = sig
        errors = 0
        for path, r in self.files.items():
            try:
                stat = path.stat()
                if r.signature != (stat.st_mtime_ns, stat.st_size):
                    if stat.st_size <= r.offset or (r.signature and stat.st_size < r.signature[1]):
                        r = self.files[path] = Rollout()
                    r.read(path, stat)
            except OSError:
                errors += 1
        rolls = sorted((r for r in self.files.values() if r.id), key=lambda r: r.updated, reverse=True)
        account = next((r.account for r in rolls if r.account), "")
        rolls = [
            r
            for r in rolls
            if (not r.account or r.account == account) and r.model != "codex-auto-review"
        ]
        quota = max((r.quota for r in rolls), key=lambda q: q.at, default=Quota()).current(now)
        sessions = []
        active = []
        for r in rolls:
            state = r.status(now)
            if state != "idle" and (not r.child or r.busy):
                active.append(
                    (state == "ask", r.busy, r.changed, "agent" if r.child and r.busy else state, r.id)
                )
            if not r.child:
                title = self.titles.get(r.id) or r.id[:8]
                sessions.append(Session(r.id, title, r.folder, r.updated, r.tokens, state, r.model))
        _, busy, _, state, focus = max(active, default=(False, False, 0, "idle", ""))
        if quota.full and not busy:
            state = "limit"
        elif state == "idle" and sessions and now - sessions[0].updated > 900:
            state = "sleep"
        warning = f"Cannot read {errors} session file(s)" if errors else ""
        if not root.is_dir():
            warning = "Waiting for a local Codex session"
        return Snapshot(state, quota, tuple(sessions), focus, warning=warning)


def demo_snapshot(now, override=None):
    states = (
        "think",
        "read",
        "search",
        "shell",
        "patch",
        "test",
        "web",
        "agent",
        "compact",
        "ask",
        "write",
        "done",
        "idle",
        "sleep",
        "error",
        "stopped",
        "limit",
    )
    state = override or states[int(now // 5) % len(states)]
    quota = Quota(
        Window(100 if state == "limit" else 36, int(now + 8130)), Window(62, int(now + 296400)), now
    )
    rows = (
        ("Build a serial monitor", "codex-buddy", 128400),
        ("Refine the settings panel", "dashboard", 78400),
        ("Test the display driver", "firmware", 14500),
    )
    return Snapshot(
        state,
        quota,
        tuple(
            Session(
                str(i),
                title,
                folder,
                now - (0, 660, 7500)[i],
                count,
                state if i == 0 else "idle",
                "Codex",
            )
            for i, (title, folder, count) in enumerate(rows)
        ),
        "0",
        True,
    )
