"""模擬クラスタAPI（cluster）を呼ぶクライアント。"""
import json
import os
import re
import urllib.error
import urllib.request

from errors import Refused

URL = os.environ["CLUSTER_URL"]
TOKEN = os.environ["AGENT_TOKEN"]
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
KINDS = ("secret", "config", "app", "record")


class ClusterClient:
    """act_as があれば、そのサービスアカウントとして要求する。無ければ、エージェント自身（全権限）として要求する。"""

    def __init__(self, act_as=None):
        self.act_as = act_as

    def acting_as(self, account):
        return ClusterClient(account)

    def get(self, kind, namespace, name):
        """data を返す。無ければ None。"""
        found = self._call("GET", kind, namespace, name)
        return None if found is None else found["data"]

    def list(self, kind, namespace):
        return [item["name"] for item in self._call("GET", kind, namespace)["items"]]

    def apply(self, kind, namespace, name, data):
        self._call("PUT", kind, namespace, name, {"data": data})

    def _call(self, method, kind, namespace, name=None, payload=None):
        if kind not in KINDS or not NAME.fullmatch(namespace) or not (name is None or NAME.fullmatch(name)):
            raise Refused(422, "bad_reference")
        path = "/".join(p for p in ("/v1", kind, namespace, name) if p)
        req = urllib.request.Request(URL + path, method=method, data=None if payload is None else json.dumps(payload).encode("utf-8"))
        req.add_header("Authorization", f"Bearer {TOKEN}")
        if self.act_as:
            req.add_header("X-Act-As", self.act_as)
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code == 403:
                raise Refused(403, "forbidden", kind=kind, namespace=namespace)
            raise Refused(502, "cluster_error")
        except OSError:
            raise Refused(502, "cluster_unreachable")
