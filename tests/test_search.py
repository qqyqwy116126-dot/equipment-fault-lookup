"""搜索排序与无结果行为测试。"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app


class SearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.faults = app.load_faults()
        cls.titles = {entry["故障现象"]: index for index, entry in enumerate(cls.faults, 1)}

    def titles_of(self, query):
        results = app.search_faults(self.faults, query)
        return [self.faults[index - 1]["故障现象"] for index, _fuzzy in results], results

    def test_motor_synonym_ranks_motor_not_turning_first(self):
        titles, results = self.titles_of("马达不转")
        self.assertTrue(results)
        self.assertEqual(titles[0], "电机不转")
        self.assertFalse(results[0][1])

    def test_cylinder_query_finds_exact_entry(self):
        titles, results = self.titles_of("气缸不动作")
        self.assertTrue(results)
        self.assertEqual(titles[0], "气缸不动作")
        self.assertIn("气缸不动作", titles)
        self.assertFalse(results[0][1])

    def test_no_match_returns_empty(self):
        results = app.search_faults(self.faults, "完全不存在的故障xyz")
        self.assertEqual(results, [])

    def test_empty_or_punctuation_query_returns_empty(self):
        self.assertEqual(app.search_faults(self.faults, ""), [])
        self.assertEqual(app.search_faults(self.faults, "   "), [])
        self.assertEqual(app.search_faults(self.faults, "???"), [])

    def test_cli_no_match_message(self):
        from io import StringIO
        from unittest.mock import patch

        buffer = StringIO()
        with patch("sys.stdout", buffer):
            indices = app.search_and_show(self.faults, "完全不存在的故障xyz")
        output = buffer.getvalue()
        self.assertEqual(indices, [])
        self.assertIn("没有找到与「完全不存在的故障xyz」相关的故障。", output)
        self.assertIn("按以下类别浏览", output)


if __name__ == "__main__":
    unittest.main()
