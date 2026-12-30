"""网页处理函数与 HTTP 接口测试。"""

import sys
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app
import web


class WebRenderTests(unittest.TestCase):
    def test_escape_helper(self):
        raw = '<script>alert("x")</script>'
        escaped = web.escape(raw)
        self.assertNotIn("<script>", escaped)
        self.assertIn("&lt;script&gt;", escaped)
        self.assertIn("&quot;", escaped)

    def test_detail_escapes_entry_fields(self):
        faults = [
            {
                "类别": "电机<script>",
                "故障现象": "测试<b>现象</b>",
                "关键词": ["词<1>"],
                "可能原因": ["原因&危险"],
                "排查步骤": ["步骤<img src=x>"],
                "安全提醒": ["断电<script>alert(1)</script>"],
                "常用工具": ["表\"具"],
            }
        ]
        html, status = web.render_detail(faults, 1)
        self.assertEqual(status, 200)
        self.assertNotIn("<script>", html)
        self.assertNotIn("<b>现象</b>", html)
        self.assertNotIn("<img src=x>", html)
        self.assertIn("测试&lt;b&gt;现象&lt;/b&gt;", html)
        self.assertIn("原因&amp;危险", html)
        self.assertIn("断电&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("表&quot;具", html)


class WebHandlerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.faults = app.load_faults()
        cls.server = web.make_server("127.0.0.1", 0, cls.faults)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def get(self, path):
        url = "http://127.0.0.1:{}{}".format(self.port, path)
        with urlopen(url, timeout=5) as response:
            body = response.read().decode("utf-8")
            return response.status, response.headers.get("Content-Type"), body

    def test_home_page(self):
        status, content_type, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        self.assertIn("设备故障速查表", body)
        self.assertIn("搜索故障", body)
        self.assertIn("伺服系统", body)
        self.assertIn(web.FOOTER[:12], body)

    def test_search_page_ranked_results(self):
        status, _content_type, body = self.get("/search?q=" + quote("马达不转"))
        self.assertEqual(status, 200)
        self.assertIn("电机不转", body)
        self.assertIn("/fault?id=1", body)
        first = body.find("电机不转")
        servo = body.find("伺服电机不转")
        self.assertGreater(first, 0)
        if servo != -1:
            self.assertLess(first, servo)

    def test_search_cylinder(self):
        status, _content_type, body = self.get("/search?q=" + quote("气缸不动作"))
        self.assertEqual(status, 200)
        self.assertIn("气缸不动作", body)

    def test_search_escapes_query(self):
        payload = '<script>alert(1)</script>'
        status, _content_type, body = self.get("/search?q=" + quote(payload))
        self.assertEqual(status, 200)
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", body)

    def test_detail_page(self):
        status, _content_type, body = self.get("/fault?id=1")
        self.assertEqual(status, 200)
        self.assertIn("电机不转", body)
        self.assertIn("可能原因", body)
        self.assertIn("排查步骤", body)
        self.assertIn("安全提醒", body)
        self.assertIn("常用工具", body)
        self.assertIn("断电", body)

    def test_category_page(self):
        status, _content_type, body = self.get("/category?name=" + quote("气动真空"))
        self.assertEqual(status, 200)
        self.assertIn("真空吸盘吸不住工件", body)

    def test_missing_detail_returns_404(self):
        with self.assertRaises(HTTPError) as caught:
            self.get("/fault?id=9999")
        self.assertEqual(caught.exception.code, 404)
        body = caught.exception.read().decode("utf-8")
        self.assertIn("未找到该故障", body)

    def test_no_match_search_page(self):
        status, _content_type, body = self.get("/search?q=" + quote("完全不存在的故障xyz"))
        self.assertEqual(status, 200)
        self.assertIn("没有找到与「完全不存在的故障xyz」相关的故障。", body)


if __name__ == "__main__":
    unittest.main()
