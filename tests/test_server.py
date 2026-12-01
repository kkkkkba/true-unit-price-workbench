import copy
import json
from pathlib import Path
import sys
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import Handler, ThreadingHTTPServer, sample, calculate


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = "http://127.0.0.1:%d" % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def post(self, data, origin=None):
        headers = {"Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        return urllib.request.urlopen(urllib.request.Request(self.url + "/api/compare", data=json.dumps(data).encode(), headers=headers))

    def test_real_http_sample_and_comparison(self):
        with urllib.request.urlopen(self.url + "/api/sample") as response:
            data = json.load(response)
        with self.post(data) as response:
            result = json.load(response)
        self.assertEqual(result["groups"][0]["unit_best"], "冷萃 B：0.5L 单瓶")
        self.assertEqual(result["groups"][0]["total_best"], "冷萃 A：200ml 单瓶")
        self.assertTrue(any("已过期" in note for row in result["rows"] for note in row["notes"]))

    def test_static_does_not_expose_git_or_parent(self):
        for path in ("/.git/config", "/server.py", "/../README.md", "/web/../../README.md"):
            with self.subTest(path=path), self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(self.url + path)
            self.assertEqual(error.exception.code, 404)

    def test_cross_origin_request_is_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post(sample(), "https://example.org")
        self.assertEqual(error.exception.code, 403)

    def test_invalid_price_is_a_400_with_actionable_message(self):
        data = sample()
        data["options"][0]["price"] = "-5"
        with self.assertRaises(urllib.error.HTTPError) as error:
            self.post(data)
        self.assertEqual(error.exception.code, 400)
        self.assertIn("输入需修正", json.load(error.exception)["error"])

    def test_group_dimensions_not_mixed(self):
        data = sample()
        data["options"].append(dict(data["options"][0], name="重量案例", unit="g"))
        result = calculate(data)
        self.assertEqual(len(result["groups"]), 2)

    def test_unrounded_unit_price_decides_ties(self):
        data = sample()
        base = dict(data["options"][0], amount="100", unit="g", coupons=[], direct_discount="0", shipping="0")
        data["options"] = [dict(base, name="first", amount="1000", price="10.04"), dict(base, name="second", amount="1000", price="10.01")]
        self.assertEqual(calculate(data)["groups"][0]["unit_best"], "second")


if __name__ == "__main__":
    unittest.main()
