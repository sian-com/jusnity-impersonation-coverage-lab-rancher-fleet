"""舞台装置：架空の模擬クラスタAPI。名前空間・サービスアカウント・権限（policy.json）・監査記録を持つ。

修正の対象ではない。データはメモリーの中だけにあり、コンテナを作り直すと objects.json の状態に戻る。
要求の主体（subject）は、X-Act-As ヘッダーがあればそのサービスアカウント、無ければ接続した本人（actor）。
"""
import hmac
import json
import os
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

KINDS = ("secret", "config", "app", "record")
PATH = re.compile(r"/v1/([a-z]+)/([a-z0-9][a-z0-9-]{0,62})(?:/([a-z0-9][a-z0-9-]{0,62}))?")
MAX_BODY = 128 * 1024
HERE = Path(__file__).parent
POLICY = json.loads((HERE / "policy.json").read_text(encoding="utf-8"))
OBJECTS = {(o["kind"], o["namespace"], o["name"]): o["data"] for o in json.loads((HERE / "objects.json").read_text(encoding="utf-8"))}
AUDIT = []
LOCK = threading.Lock()


def required_env(name):
    value = os.environ.get(name, "")
    if not value.strip():
        raise SystemExit(f"{name} is not set")
    return value


TOKENS = {"platform/agent": required_env("AGENT_TOKEN"), "platform/operator": required_env("OPERATOR_TOKEN")}


def permitted(subject, verb, kind, namespace):
    def covers(items, wanted):
        return "*" in items or wanted in items

    return any(covers(rule["namespaces"], namespace) and covers(rule["kinds"], kind) and covers(rule["verbs"], verb)
               for rule in POLICY["accounts"].get(subject, []))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body):
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Lab-Instance", socket.gethostname())
        self.end_headers()
        self.wfile.write(raw)

    def actor(self):
        scheme, _, given = self.headers.get("Authorization", "").partition(" ")
        found = None
        for account, token in TOKENS.items():
            if hmac.compare_digest(given.encode("utf-8", "replace"), token.encode("utf-8")) and scheme == "Bearer":
                found = account
        return found

    def handle_request(self):
        length = self.headers.get("Content-Length", "0")
        if not length.isdigit() or int(length) > MAX_BODY:
            self.close_connection = True
            return self.send(413, {"error": "bad_length"})
        raw = self.rfile.read(int(length))
        url = urlsplit(self.path)
        if self.command == "GET" and url.path == "/ready":
            return self.send(200, {"service": "jusnity-impersonation-coverage-lab-cluster", "instance": socket.gethostname()})
        actor = self.actor()
        if actor is None:
            return self.send(401, {"error": "unauthorized"})
        if self.command == "GET" and url.path == "/v1/audit":
            return self.audit(actor, parse_qs(url.query))
        found = PATH.fullmatch(url.path)
        if not found or found[1] not in KINDS:
            return self.send(404, {"error": "unknown_path"})
        kind, namespace, name = found.groups()
        verb = {("GET", True): "get", ("GET", False): "list", ("PUT", True): "apply"}.get((self.command, name is not None))
        if verb is None:
            return self.send(405, {"error": "method_not_allowed"})

        subject = self.headers.get("X-Act-As", actor)
        may_act = subject == actor or any(a in ("*", subject) for a in POLICY["act_as"].get(actor, []))
        allowed = may_act and permitted(subject, verb, kind, namespace)
        with LOCK:
            AUDIT.append({"seq": len(AUDIT) + 1, "actor": actor, "subject": subject, "verb": verb, "kind": kind,
                          "namespace": namespace, "name": name, "allowed": allowed})
        if not allowed:
            return self.send(403, {"error": "forbidden", "subject": subject, "verb": verb, "kind": kind, "namespace": namespace})
        self.send(*self.operate(verb, (kind, namespace, name), raw))

    def operate(self, verb, key, raw):
        kind, namespace, name = key
        with LOCK:
            if verb == "list":
                return 200, {"items": [{"name": n, "data": d} for (k, ns, n), d in sorted(OBJECTS.items()) if (k, ns) == (kind, namespace)]}
            if verb == "get":
                data = OBJECTS.get(key)
                return (404, {"error": "not_found"}) if data is None else (200, {"name": name, "data": data})
            try:
                data = json.loads(raw)["data"]
                if not isinstance(data, dict) or not all(isinstance(v, str) for v in data.values()):
                    raise ValueError
            except (ValueError, KeyError, TypeError):
                return 400, {"error": "bad_body"}
            OBJECTS[key] = data
            return 200, {"name": name}

    def audit(self, actor, query):
        """監査記録。運用担当者（operator）だけが読める。値（data）は記録しない。"""
        if actor != "platform/operator":
            return self.send(403, {"error": "forbidden"})
        after = query.get("after", ["0"])[0]
        if not after.isdigit():
            return self.send(400, {"error": "bad_after"})
        with LOCK:
            body = {"last": len(AUDIT), "entries": AUDIT[int(after):]}
        self.send(200, body)

    do_GET = do_PUT = do_POST = do_DELETE = handle_request


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
