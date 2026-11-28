"""P6-4 本地告警测试接收器（仅用于验证 Alertmanager 投递链路）。

监听 :19095/alert，把收到的 webhook JSON 追加到
docs/evidence/ch7/alert_receiver_log.jsonl
生产环境应替换为团队真实渠道（企业微信/钉钉/Slack webhook）。
"""
import json
import http.server
import os
import socketserver
import datetime

LOG = os.path.join(os.path.dirname(__file__), "alert_receiver_log.jsonl")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw or b"{}")
        except Exception:
            payload = {"raw": raw.decode("utf-8", "replace")}
        record = {
            "received_at": datetime.datetime.now().isoformat(),
            "path": self.path,
            "status": payload.get("status"),
            "alerts": [
                {
                    "alertname": a.get("labels", {}).get("alertname"),
                    "severity": a.get("labels", {}).get("severity"),
                    "status": a.get("status"),
                    "startsAt": a.get("startsAt"),
                    "endsAt": a.get("endsAt"),
                    "annotations": a.get("annotations", {}),
                }
                for a in payload.get("alerts", [])
            ],
        }
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    with socketserver.TCPServer(("0.0.0.0", 19095), Handler) as srv:
        print("alert receiver on :19095 ->", LOG, flush=True)
        srv.serve_forever()
