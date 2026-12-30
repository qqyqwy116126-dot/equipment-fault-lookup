"""故障数据校验测试。"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app

REQUIRED_TEXT = ("类别", "故障现象")
REQUIRED_LISTS = ("关键词", "可能原因", "排查步骤")
EXPECTED_CATEGORIES = {
    "电机",
    "气动",
    "传感器",
    "PLC/电气控制",
    "变频器",
    "液压",
    "传动/机械",
    "伺服系统",
    "步进电机",
    "润滑",
    "冷却/温控",
    "气动真空",
}


class DataValidationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.faults = app.load_faults()
        with open(app.DATA_FILE, "r", encoding="utf-8") as file:
            cls.raw = json.load(file)

    def test_about_sixty_entries(self):
        self.assertGreaterEqual(len(self.faults), 55)
        self.assertLessEqual(len(self.faults), 70)
        self.assertEqual(len(self.faults), len(self.raw))

    def test_required_fields_and_types(self):
        for index, entry in enumerate(self.faults, 1):
            with self.subTest(index=index, title=entry.get("故障现象")):
                self.assertIsInstance(entry, dict)
                for field in REQUIRED_TEXT:
                    self.assertIn(field, entry)
                    self.assertTrue(app.is_text(entry[field]))
                for field in REQUIRED_LISTS:
                    self.assertIn(field, entry)
                    self.assertTrue(app.is_text_list(entry[field]))
                self.assertIn("安全提醒", entry)
                safety = entry["安全提醒"]
                self.assertTrue(app.is_text(safety) or app.is_text_list(safety))
                if "常用工具" in entry:
                    self.assertTrue(app.is_text_list(entry["常用工具"], allow_empty=True))

    def test_no_duplicate_symptoms(self):
        titles = [entry["故障现象"].strip() for entry in self.faults]
        self.assertEqual(len(titles), len(set(titles)))

    def test_expected_categories_present(self):
        found = {entry["类别"] for entry in self.faults}
        self.assertTrue(EXPECTED_CATEGORIES.issubset(found))

    def test_safety_notes_are_practical(self):
        joined = []
        for entry in self.faults:
            safety = entry["安全提醒"]
            if isinstance(safety, str):
                joined.append(safety)
            else:
                joined.extend(safety)
        text = "\n".join(joined)
        self.assertIn("断电", text)
        self.assertIn("挂牌", text)
        self.assertIn("验电", text)
        self.assertTrue("泄压" in text or "释放" in text)
        self.assertTrue("支撑" in text or "负载" in text)

    def test_load_faults_rejects_duplicate_titles(self):
        sample = [
            {
                "类别": "电机",
                "故障现象": "重复现象",
                "关键词": ["重复"],
                "可能原因": ["原因"],
                "排查步骤": ["步骤"],
                "安全提醒": ["断电挂牌"],
            },
            {
                "类别": "电机",
                "故障现象": "重复现象",
                "关键词": ["重复二"],
                "可能原因": ["原因"],
                "排查步骤": ["步骤"],
                "安全提醒": ["断电挂牌"],
            },
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".json", encoding="utf-8", delete=False) as file:
            json.dump(sample, file, ensure_ascii=False)
            path = Path(file.name)
        try:
            with self.assertRaises(app.DataError):
                app.load_faults(path)
        finally:
            if path.exists():
                path.unlink()


if __name__ == "__main__":
    unittest.main()
