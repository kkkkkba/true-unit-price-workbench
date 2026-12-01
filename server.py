#!/usr/bin/env python3
"""Python 3.9+ | stdlib | python server.py --port 8766 | local-only price comparison."""
import argparse
import datetime as dt
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
from compare import compare, money, report

STATIC = {"/": ("index.html", "text/html; charset=utf-8"),
          "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/style.css": ("style.css", "text/css; charset=utf-8")}
MAX_BYTES = 1024 * 1024


def sample():
    data = json.loads((ROOT / "examples/coffee.json").read_text(encoding="utf-8"))
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    data["as_of"] = now.isoformat(timespec="seconds")
    for item in data["options"]:
        for coupon in item["coupons"]:
            if "end" in coupon:
                offset = -1 if coupon["name"] == "过期券" else 2
                coupon["end"] = (now.date() + dt.timedelta(days=offset)).isoformat()
    return data


def calculate(data):
    now, rows = compare(data)
    groups = {}
    for row in rows:
        groups.setdefault((row["group"], row["dimension"]), []).append(row)
    recommendations = []
    for (group, dimension), values in groups.items():
        cheapest = min(values, key=lambda x: x["total"])
        best = values[0]
        recommendations.append({"group": group, "dimension": dimension,
                                "unit_best": best["name"], "unit_price": format(money(best["unit_price"]), ".2f"),
                                "label": best["label"], "total_best": cheapest["name"],
                                "total_price": format(cheapest["total"], ".2f")})
    encoded = [{key: format(money(value), ".2f") if isinstance(value, Decimal) and key != "quantity"
                else format(value, "f") if isinstance(value, Decimal) else value
                for key, value in row.items()} for row in rows]
    return {"as_of": now.isoformat(), "rows": encoded, "groups": recommendations,
            "markdown": report(now, rows)}


class Handler(BaseHTTPRequestHandler):
    server_version = "TrueUnitPrice/1.0"

    def send(self, status, content, content_type="application/json; charset=utf-8"):
        raw = content if isinstance(content, bytes) else json.dumps(content, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/api/sample":
            self.send(200, sample())
        elif route == "/api/health":
            self.send(200, {"ok": True, "version": "1.0", "local_only": True})
        elif route in STATIC:
            name, content_type = STATIC[route]
            self.send(200, (ROOT / "web" / name).read_bytes(), content_type)
        else:
            self.send(404, {"error": "页面不存在"})

    def do_POST(self):
        if urlsplit(self.path).path != "/api/compare":
            return self.send(404, {"error": "接口不存在"})
        # Browser cross-site requests must never drive this loopback service.
        if self.headers.get("Origin") not in (None, "http://127.0.0.1:" + str(self.server.server_port),
                                              "http://localhost:" + str(self.server.server_port)):
            return self.send(403, {"error": "请从本机页面计算"})
        if self.headers.get_content_type() != "application/json":
            return self.send(415, {"error": "请发送 JSON 数据"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BYTES:
                return self.send(413, {"error": "输入应为 1 字节至 1MB"})
            content = self.rfile.read(length)
            data = json.loads(content.decode("utf-8-sig"))
            self.send(200, calculate(data))
        except (ValueError, KeyError, TypeError, UnicodeError) as exc:
            self.send(400, {"error": "输入需修正：" + str(exc)[:240]})

    def log_message(self, _format, *args):
        pass  # Do not log user price input or browsing history.


def main():
    parser = argparse.ArgumentParser(description="券后真价：只在本机计算")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port 应在 1–65535 之间")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print("券后真价：http://127.0.0.1:%d；Ctrl+C 停止" % server.server_port, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
