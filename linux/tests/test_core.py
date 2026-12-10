import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clawd_widget import mascot, sessions, skins, usage  # noqa: E402

SAMPLE = """You are currently using your subscription to power your Claude Code usage

Current session: 10% used · resets Oct 17, 5:19am (Europe/Moscow)
Current week (all models): 26% used · resets Oct 19 at 6am (Europe/Moscow)
Current week (Fable): 19% used · resets Oct 19, 5:59pm (Europe/Moscow)

What's contributing to your limits usage?
Approximate, based on local sessions on this machine.

Last 24h · 1043 requests · 28 sessions
  73% of your usage was at >150k context
  13% of your usage came from subagent-heavy sessions
  Top skills: /dataviz 2%, /chrome-browser 1%
  Some brand new metric 5%

Last 7d · 1 request · 1 session
  78% of your usage was at >150k context
"""


class UsageTest(unittest.TestCase):
    def test_parse(self):
        now = datetime(2026, 10, 16, 12, 0)
        u = usage.parse(SAMPLE, now)
        self.assertEqual((u["session"], u["week"], u["fable"]), (10, 26, 19))
        self.assertEqual(u["session_reset"], datetime(2026, 10, 17, 5, 19))
        self.assertEqual(u["week_reset"], datetime(2026, 10, 19, 6, 0))
        self.assertEqual(u["fable_reset"], datetime(2026, 10, 19, 17, 59))
        self.assertEqual(u["day"]["requests"], 1043)
        self.assertEqual(u["day"]["sessions"], 28)
        self.assertEqual(len(u["day"]["lines"]), 4)
        self.assertEqual(u["week7"]["requests"], 1)

    def test_no_resets_is_zero(self):
        u = usage.parse("Current session: 0% used\nCurrent week (all models): 0% used\n")
        self.assertEqual(u["session"], 0)
        self.assertIsNone(u["session_reset"])
        self.assertIsNone(u["fable"])

    def test_new_year(self):
        self.assertEqual(usage.parse_reset("Jan 2, 12am", datetime(2026, 12, 31, 10)), datetime(2027, 1, 2, 0, 0))
        self.assertEqual(usage.parse_reset("Dec 31, 12pm", datetime(2026, 12, 31, 10)), datetime(2026, 12, 31, 12, 0))

    def test_garbage(self):
        self.assertIsNone(usage.parse("Error: not logged in"))

    def test_stats_and_hearts(self):
        self.assertEqual(usage.format_stat("73% of your usage was at >150k context"), "73% at >150k context")
        self.assertEqual(usage.format_stat("Some brand new metric 5%"), "Some brand new metric 5%")
        self.assertEqual([usage.hearts_halves(p) for p in (0, 10, 50, 99, 100)], [6, 6, 3, 1, 0])
        self.assertEqual([usage.bar_level(p) for p in (59, 60, 85)], ["ok", "warn", "crit"])
        now = datetime(2026, 1, 1)
        self.assertEqual(usage.format_left(datetime(2026, 1, 1, 2, 43), now), "2h 43m")
        self.assertEqual(usage.format_left(datetime(2026, 1, 4, 7, 5), now), "3d 7h")


class SessionsTest(unittest.TestCase):
    def test_dead_and_foreign_pids_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            # Our own pid is alive but is python, not Claude Code; 999999 is not alive.
            for pid in (os.getpid(), 999999):
                Path(d, f"{pid}.json").write_text(json.dumps({"pid": pid, "status": "busy", "cwd": "/x/proj"}))
            Path(d, "bad.json").write_text("{not json")
            self.assertEqual(sessions.scan(Path(d)), [])

    def test_summary(self):
        mk = lambda st: sessions.Session(1, "a", "", st, "", "", "")  # noqa: E731
        self.assertEqual(sessions.summary([mk("busy"), mk("waiting"), mk("idle"), mk("")]), (4, 1, 1))


class MascotTest(unittest.TestCase):
    def test_shape(self):
        g = mascot._grid(mascot.Frame())
        rows = ["".join(" .#"[g[x][y]] for x in range(18)) for y in range(12)]
        self.assertEqual(rows[4], " " + "." * 17)
        self.assertEqual(rows[2][5], "#")

    def test_moods_run(self):
        sk = skins.get("tophat")
        self.assertTrue(sk.layers)
        m = mascot.Mascot()
        for mood in ("sleep", "idle", "work", "wait", "dead", "idle"):
            for _ in range(150):
                tk = m.step(mood, 60, busy=2, halves=3)
                mascot.build_pixels(tk.frame, sk)
        for act in mascot.SEQS:
            m.start(act)
            while m.act:
                mascot.build_pixels(m.step("idle", 60).frame, sk)
        self.assertEqual(mascot.mood_for(100, 3, 1, 1), "dead")
        self.assertEqual(mascot.mood_for(10, 3, 1, 1), "wait")
        self.assertEqual(mascot.mood_for(10, 0, 0, 0), "sleep")

    def test_all_skins_load(self):
        self.assertGreater(len(skins.all_skins()), 20)


if __name__ == "__main__":
    unittest.main()
