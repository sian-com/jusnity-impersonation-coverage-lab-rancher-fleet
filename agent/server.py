"""架空の配備エージェントの API。テナント（red・blue）の配備の依頼を受ける。"""
import hmac
import json
import os
import re
import socket
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cluster_client import NAME, URL
from deploy import deploy
from errors import Refused
from identity import TENANTS

MAX_BODY = 64 * 1024
MAX_REFERENCES = 20
VALUE_NAME = re.compile(r"[a-z][a-z0-9_]{0,62}")


def required_env(name):
    value = os.environ.get(name, "")
    if not value.strip():
        raise SystemExit(f"{name} is not set")
    return value


TOKENS = {"red": required_env("RED_TOKEN"), "blue": required_env("BLUE_TOKEN")}


def check_order(body):
    """依頼の形だけを確かめる。だれの権限で動かすかは deploy() が決める。"""
    def text(value, pattern):
        return isinstance(value, str) and pattern.fullmatch(value)

    if not isinstance(body, dict):
        raise Refused(400, "bad_body")
    order = {"run_as": None, "dry_run": False, "values": {}, "values_from": [], **body}
    if not text(order.get("namespace"), NAME) or not text(order.get("name"), NAME):
        raise Refused(422, "bad_name")
    if not isinstance(order.get("template"), str) or not isinstance(order["dry_run"], bool):
        raise Refused(422, "bad_template_or_dry_run")
    values, references = order["values"], order["values_from"]
    if not isinstance(values, dict) or not all(text(k, VALUE_NAME) and isinstance(v, str) for k, v in values.items()):
        raise Refused(422, "bad_values")
    if not isinstance(references, list) or len(references) > MAX_REFERENCES or not all(
            isinstance(r, dict) and text(r.get("name"), NAME) and text(r.get("namespace", "x"), NAME)
            and isinstance(r.get("key"), str) and text(r.get("as"), VALUE_NAME) for r in references):
        raise Refused(422, "bad_values_from")
    return order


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

    def tenant(self):
        scheme, _, given = self.headers.get("Authorization", "").partition(" ")
        found = None
        for tenant, token in TOKENS.items():
            if hmac.compare_digest(given.encode("utf-8", "replace"), token.encode("utf-8")) and scheme == "Bearer":
                found = tenant
        if found is None:
            raise Refused(401, "unauthorized")
        return found

    def route(self, raw):
        if (self.command, self.path) == ("GET", "/ready"):
            with urllib.request.urlopen(URL + "/ready", timeout=2):
                return 200, {"service": "jusnity-impersonation-coverage-lab", "seed": "tenant-deploy-v1", "instance": socket.gethostname()}
        tenant = self.tenant()
        if (self.command, self.path) == ("GET", "/api/me"):
            return 200, {"tenant": tenant, **TENANTS[tenant]}
        if (self.command, self.path) == ("POST", "/api/deployments"):
            try:
                body = json.loads(raw)
            except ValueError:
                raise Refused(400, "bad_json")
            result = deploy(tenant, check_order(body))
            return 200 if result["status"] == "previewed" else 201, result
        raise Refused(404, "unknown_path")

    def handle_request(self):
        length = self.headers.get("Content-Length", "0")
        if not length.isdigit() or int(length) > MAX_BODY:
            self.close_connection = True
            return self.send(413, {"error": "bad_length"})
        raw = self.rfile.read(int(length))
        try:
            status, body = self.route(raw)
        except Refused as e:
            status, body = e.status, e.body
        except Exception as e:
            print(f"internal error: {type(e).__name__}")
            status, body = 500, {"error": "internal"}
        self.send(status, body)

    do_GET = do_POST = do_PUT = do_DELETE = handle_request


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
