import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from clawd_widget import history, i18n, locales, sysload, usage  # noqa: E402


class I18nTest(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_catalogs_complete(self):
        en = locales.CATALOGS["en"]
        for lang, cat in locales.CATALOGS.items():
            self.assertEqual(set(cat), set(en), lang)
            self.assertEqual(len(cat["days"]), 7, lang)
            self.assertIn(lang, locales.LANGUAGES)

    def test_fallback_and_plural(self):
        i18n.set_language("tr")
        self.assertEqual(i18n.t("ui.week"), "HAFTA")
        self.assertEqual(i18n.t("no.such.key", "x"), "x")
        i18n.set_language("ru")
        self.assertEqual([i18n.plural(n, "session") for n in (1, 3, 5, 11, 21, 22)],
                         ["сессия", "сессии", "сессий", "сессий", "сессия", "сессии"])
        i18n.set_language("en")
        self.assertEqual(i18n.plural(1, "request"), "request")
        self.assertEqual(i18n.plural(2, "request"), "requests")
        i18n.set_language("xx")
        self.assertEqual(i18n.language(), "en")

    def test_localized_spans(self):
        now = datetime(2026, 1, 1, 0, 0)
        i18n.set_language("tr")
        self.assertEqual(usage.format_left(datetime(2026, 1, 1, 2, 3), now), "2s 03dk")
        self.assertEqual(i18n.day_name(datetime(2026, 12, 7)), "Pzt")


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "h.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_dedupe_and_reload(self):
        now = int(datetime.now().timestamp()) - 3600
        h = history.History(self.path)
        self.assertTrue(h.add(10, 20, now))
        self.assertFalse(h.add(10, 20, now + 60))        # same values within the step
        self.assertTrue(h.add(11, 20, now + 60))
        self.assertTrue(h.add(None, 20, now + 120))
        self.assertEqual(history.History(self.path).samples[-1][1], -1)
        m = history.unix_minute(now + 60)
        self.assertEqual(h.sample_at(m)[1], 11)
        self.assertEqual(h.sample_at(m + 5)[1], -1)
        self.assertEqual(h.sample_at(m - 10), None)        # before the first sample
        self.assertIsNone(h.sample_at(m + 1 + history.GAP_MINUTES + 5))

    def test_project_scan(self):
        root = os.path.join(self.tmp.name, "projects")
        os.makedirs(os.path.join(root, "-home-u-a"))
        os.makedirs(os.path.join(root, "-home-u-b"))
        ts = datetime.fromtimestamp(datetime.now().timestamp() - 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def line(cwd, mid, model, n):
            return json.dumps({"cwd": cwd, "message": {"id": mid, "model": model,
                               "usage": {"input_tokens": n, "output_tokens": 0}}, "timestamp": ts},
                              separators=(",", ":")) + "\n"
        with open(os.path.join(root, "-home-u-a", "s.jsonl"), "w") as f:
            f.write(line("/home/u/a", "msg_1", "claude-opus-5-5", 1000))
            f.write(line("/home/u/a", "msg_1", "claude-opus-5-5", 1000))   # same reply twice
        with open(os.path.join(root, "-home-u-b", "s.jsonl"), "w") as f:
            f.write(line("/home/u/b", "msg_2", "claude-haiku-5", 1000))
        cache = {}
        r = history.scan_projects(root, cache, history.unix_minute() - 7 * 1440)
        self.assertAlmostEqual(r["total"]["a"], 4000)
        self.assertAlmostEqual(r["total"]["b"], 100)
        self.assertEqual(r["paths"]["a"], "/home/u/a")
        # Nothing appended: the next scan reads nothing new and keeps the totals.
        r2 = history.scan_projects(root, cache, history.unix_minute() - 7 * 1440)
        self.assertEqual(r2["total"], r["total"])


class SysLoadTest(unittest.TestCase):
    def test_ram(self):
        used, total = sysload.read_ram()
        self.assertGreater(total, 0)
        self.assertLessEqual(used, total)

    def test_nvidia_parse_and_select(self):
        out = "NVIDIA GeForce RTX 4070, 2048, 12282, 17\nIntel iGPU, 10, 512, [N/A]\n"
        with mock.patch.object(sysload.shutil, "which", return_value="/usr/bin/nvidia-smi"), \
             mock.patch.object(sysload.subprocess, "run", return_value=mock.Mock(stdout=out)):
            gpus = sysload._nvidia_gpus()
        self.assertEqual(len(gpus), 2)
        self.assertEqual(gpus[0]["util"], 17)
        self.assertIsNone(gpus[1]["util"])
        self.assertEqual(sysload.select_gpu(gpus)["name"], "NVIDIA GeForce RTX 4070")
        self.assertEqual(sysload.select_gpu(gpus, "intel")["name"], "Intel iGPU")
        self.assertIsNone(sysload.select_gpu([]))

    def test_no_nvidia(self):
        with mock.patch.object(sysload.shutil, "which", return_value=None):
            self.assertEqual(sysload._nvidia_gpus(), [])


if __name__ == "__main__":
    unittest.main()
