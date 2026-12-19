import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from buddy.art import frame, STATES, FRAMES
from buddy.link import WIRE, packet, usb_frame, describe
from buddy.monitor import Monitor, Window, Quota, Snapshot, tool_state, parse_quota


class Limits(unittest.TestCase):
    def test_pace(self):
        for duration in (18000, 604800):
            now = 1000
            half = now + duration // 2
            for used, expected in ((0, 0), (25, 50), (50, 100), (75, 150), (100, 200)):
                self.assertEqual(Window(used, half).pace(duration, now), expected)
            for reset in (0, now, now - 1, now + duration, now + duration + 1):
                self.assertIsNone(Window(20, reset).pace(duration, now))

    def test_five_hour_only_and_reversed_windows(self):
        short = {"used_percent": 75, "resets_at": 10000, "window_minutes": 300}
        week = {"used_percent": 25, "resets_at": 303400, "window_minutes": 10080}
        for slots in ({"primary": short}, {"secondary": short}, {"primary": week, "secondary": short}):
            q = parse_quota(slots, 1000)
            dual = slots.get("primary") == week
            self.assertEqual(q.short.pace(18000, 1000), 150)
            self.assertEqual(q.week is not None, dual)
            data = WIRE.unpack(packet(Snapshot("read", q), 1000, 0))
            self.assertEqual(data[3:5], (75, 25 if dual else 255))
            self.assertEqual(data[-2:], (9000, 302400 if dual else 0))
            self.assertIsNone(q.current(10000).short)
            if dual:
                self.assertIsNotNone(q.current(10000).week)

    def test_week_only_primary(self):
        q = parse_quota(
            {"primary": {"used_percent": 33, "window_minutes": 10080, "resets_at": 1700000000}}, 1
        )
        self.assertEqual(q.week, Window(33, 1700000000))
        self.assertIsNone(q.short)
        self.assertIsNone(q.current(1700000000).week)

    def test_expiry_and_invalid(self):
        slots = {
            "primary": {"used_percent": 23, "window_minutes": 300, "resets_at": 20},
            "secondary": {"used_percent": 100, "window_minutes": 10080, "resets_at": 42},
        }
        q = parse_quota(slots, 10)
        self.assertEqual(q.current(19).short, Window(23, 20))
        self.assertTrue(q.current(20).full)
        self.assertIsNone(q.current(20).short)
        self.assertFalse(q.current(42).full)
        self.assertIsNone(parse_quota(dict(slots, limit_id="code_review"), 10))
        for pct in ("NaN", "Inf", -1, None, "bad"):
            self.assertIsNone(
                parse_quota({"primary": {"window_minutes": 300, "used_percent": pct}}, 10)
            )

    def test_packet(self):
        s = Snapshot("patch", Quota(None, Window(0, 200), 90))
        data = packet(s, 100, 2)
        self.assertEqual(len(data), 20)
        self.assertEqual(WIRE.unpack(data)[:7], (b"CB", 1, 5, 255, 0, 0, 2))
        self.assertEqual(WIRE.unpack(data)[-2:], (0, 100))
        self.assertEqual(len(usb_frame(data)), 44)
        self.assertEqual(WIRE.unpack(packet(s, 200, 2))[4], 255)
        self.assertEqual(describe(b"OK\xff\x02"), "USB")
        self.assertIn("59%", describe(b"OK\x3b\x03"))
        with self.assertRaises(ValueError):
            describe(b"ERR")

    def test_animated_and_unique(self):
        frames = []
        for state in STATES:
            loop = [frame(state, t) for t in range(FRAMES)]
            self.assertGreater(len(set(loop)), 4)
            self.assertTrue(all(len(f) == 48 * 48 and max(f) < 16 for f in loop))
            frames.append(loop[0])
        self.assertEqual(len(set(frames)), len(STATES))

    def test_nested_desktop_tools(self):
        for call, status in (
            ("tools.apply_patch(", "patch"),
            ("tools.web__run(", "web"),
            ("rg -n foo", "search"),
            ("Get-Content a", "read"),
            ("pytest -q", "test"),
            ("git status", "shell"),
        ):
            self.assertEqual(tool_state("exec", call), status)
        self.assertEqual(tool_state("spawn_agent"), "agent")
        self.assertEqual(tool_state("request_user_input_async"), "ask")


class Sessions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.path = self.home / "sessions" / "2026" / "12" / "01" / "rollout-example.jsonl"
        self.path.parent.mkdir(parents=True)
        self.monitor = Monitor(self.home)
        self.add("session_meta", id="first", cwd="example", creator_account_id="a")
        (self.home / "session_index.jsonl").write_text(
            '{"id":"first","thread_name":"Desk display"}\n', encoding="utf-8"
        )

    def add(self, category, kind=None, at=100, **kwargs):
        row = {
            "timestamp": datetime.fromtimestamp(at, timezone.utc).isoformat(),
            "type": category,
            "payload": dict(kwargs, type=kind),
        }
        with self.path.open("ab") as f:
            f.write(json.dumps(row).encode() + b"\n")

    def test_tail_and_idle(self):
        self.add("event_msg", "task_started")
        self.add("response_item", "custom_tool_call", name="exec", input="rg foo", call_id="a")
        self.add(
            "event_msg",
            "token_count",
            info={"total_token_usage": {"total_tokens": 830}},
            rate_limits={"primary": {"window_minutes": 10080, "used_percent": 44}},
        )
        s = self.monitor.scan(101)
        self.assertEqual(s.state, "search")
        self.assertEqual(s.sessions[0].tokens, 830)
        self.assertEqual(s.sessions[0].title, "Desk display")
        self.add("response_item", "custom_tool_call_output", at=104, call_id="a")
        self.assertEqual(self.monitor.scan(106).state, "search")
        self.assertEqual(self.monitor.scan(110).state, "think")
        self.add("event_msg", "task_complete", at=111)
        self.assertEqual(self.monitor.scan(113).state, "done")
        self.assertEqual(self.monitor.scan(140).state, "idle")
        self.assertEqual(self.monitor.scan(140).quota.week.used, 44)

    def test_error_stale_and_truncation(self):
        self.add("event_msg", "error", message="test")
        self.assertEqual(self.monitor.scan(101).state, "error")
        self.assertEqual(self.monitor.scan(150).state, "idle")
        self.path.write_bytes(b"")
        self.assertEqual(self.monitor.scan(153).sessions, ())

    def test_async_question_does_not_stick(self):
        self.add("response_item", "function_call", name="request_user_input_async", call_id="q")
        self.add("response_item", "function_call_output", call_id="q")
        self.assertEqual(self.monitor.scan(101).state, "ask")
        self.assertEqual(self.monitor.scan(109).state, "think")
        self.assertEqual(self.monitor.scan(1100).state, "sleep")

    def test_incomplete_json(self):
        self.add("event_msg", "task_started")
        with self.path.open("ab") as f:
            f.write(b'bad data\n{"timestamp":"1970-01-01T00:01:41Z","type":"event_msg",')
        self.assertEqual(self.monitor.scan(101).state, "think")
        with self.path.open("ab") as f:
            f.write(b'"payload":{"type":"turn_aborted"}}\n')
        self.assertEqual(self.monitor.scan(102).state, "stopped")

    def test_background_completion_never_masks_work(self):
        self.add("event_msg", "task_started")
        self.path = self.path.with_name("rollout-second.jsonl")
        self.add("session_meta", id="second", creator_account_id="a")
        self.add("event_msg", "task_complete", at=105)
        s = self.monitor.scan(106)
        self.assertEqual(s.state, "think")
        self.assertEqual(s.focus, "first")
        self.assertEqual(len(s.sessions), 2)

    def test_signin_change_isolates_quota(self):
        self.add(
            "event_msg",
            "token_count",
            rate_limits={"primary": {"window_minutes": 300, "used_percent": 100}},
        )
        self.assertEqual(self.monitor.scan(101).state, "limit")
        self.path = self.path.with_name("rollout-second.jsonl")
        self.add("session_meta", id="second", creator_account_id="b")
        self.add("event_msg", "task_started", at=109)
        self.assertIsNone(self.monitor.scan(110).quota.short)
