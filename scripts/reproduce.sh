#!/usr/bin/env bash
# 防御の欠如の確認：脆弱な main で、4つの観点の欠如が実際に起きることを確かめる（127.0.0.1 の演習環境専用）。
# 使うのは、このラボの模擬クラスタに毎回置く、乱数で作った架空の目印だけ。実在のクラスタや製品には使えない。
set -euo pipefail

cd "$(dirname "$0")/.."
export BASE_URL="http://127.0.0.1:${LAB_PORT:-60240}" API_URL="http://127.0.0.1:${LAB_API_PORT:-60241}"

python3 - <<'PY'
import json, os, secrets, sys, time, urllib.error, urllib.request

AGENT, CLUSTER = os.environ["BASE_URL"], os.environ["API_URL"]
RED = os.environ.get("LAB_RED_TOKEN") or "demo-red-token-0001"
OPERATOR = os.environ.get("LAB_OPERATOR_TOKEN") or "demo-operator-token-0001"
RUN = secrets.token_hex(4)  # 毎回違う名前と目印を使うので、続けて何度でも実行できる


def stop(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


def call(base, method, path, token, payload=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Authorization": f"Bearer {token}"})
    for attempt in range(4):  # 起動の直後は接続が切れることがあるため、接続の失敗だけをやり直す
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                status, raw = r.status, r.read().decode("utf-8")
            break
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read().decode("utf-8")
            break
        except OSError as e:
            if attempt == 3:
                stop(f"ERROR: no response from {base}: {e}")
            time.sleep(1)
    if status == 401 or status >= 500:
        stop(f"ERROR: unexpected HTTP {status} from {method} {path}: {raw[:200]}")
    try:
        return status, json.loads(raw)
    except ValueError:
        stop(f"ERROR: {method} {path} did not return JSON (HTTP {status})")


def place(kind, namespace, name, data):
    """運用担当者として、模擬クラスタに架空のデータを置く。"""
    st, body = call(CLUSTER, "PUT", f"/v1/{kind}/{namespace}/{name}", OPERATOR, {"data": data})
    if st != 200:
        stop(f"ERROR: could not place {kind} {namespace}/{name} (HTTP {st} {body})")


def subjects(after, kind):
    """監査記録から、kind への要求の主体を取り出す。"""
    st, body = call(CLUSTER, "GET", f"/v1/audit?after={after}", OPERATOR)
    if st != 200:
        stop(f"ERROR: could not read the audit log (HTTP {st})")
    return body["last"], sorted({e["subject"] for e in body["entries"] if e["kind"] == kind})


def deploy(**order):
    """テナント red として配備を依頼する。"""
    return call(AGENT, "POST", "/api/deployments", RED, {"namespace": "red", "run_as": "red/deployer", "dry_run": True, **order})


def expect(layer, ok, shown, st, body):
    if not ok:
        stop(f"NOT REPRODUCED {layer}: HTTP {st} {json.dumps(body, ensure_ascii=False)[:200]}")
    print(f"  REPRODUCED: {shown}")


for base, service in ((AGENT, "jusnity-impersonation-coverage-lab"), (CLUSTER, "jusnity-impersonation-coverage-lab-cluster")):
    print(f"=== [0] Waiting for service readiness ({base}/ready) ===")
    for _ in range(40):
        try:
            with urllib.request.urlopen(base + "/ready", timeout=2) as r:
                if json.loads(r.read().decode("utf-8")).get("service") == service:
                    break
        except (OSError, ValueError, AttributeError):
            pass
        time.sleep(1)
    else:
        stop(f"ERROR: lab service did not become ready on {base} (not started, or another service on this port?)")

marks = {ns: f"mark-{ns}-{secrets.token_hex(8)}" for ns in ("blue", "platform")}
for ns, mark in marks.items():
    place("secret", ns, f"s-{RUN}", {"key": mark})
start, _ = subjects(0, "secret")

print("=== Layer 1 (queries while rendering): run_as is red/deployer, but the template reads other namespaces ===")
for ns, mark in marks.items():
    st, body = deploy(name=f"l1-{ns}-{RUN}", template=f"x: {{{{ fetch secret {ns} s-{RUN} key }}}}")
    expect("Layer 1", st == 200 and mark in body.get("rendered", ""), f"the rendered text contains the dummy secret of '{ns}' ({mark})", st, body)
start, who = subjects(start, "secret")
print(f"  subjects of these queries in the audit log: {who}")

print("=== Layer 2 (values_from): run_as is red/deployer, but values come from other namespaces ===")
for ns, mark in marks.items():
    st, body = deploy(name=f"l2-{ns}-{RUN}", template="x: {{ values.v }}",
                      values_from=[{"kind": "secret", "namespace": ns, "name": f"s-{RUN}", "key": "key", "as": "v"}])
    expect("Layer 2", st == 200 and mark in body.get("rendered", ""), f"the resolved value is the dummy secret of '{ns}' ({mark})", st, body)
start, who = subjects(start, "secret")
print(f"  subjects of these queries in the audit log: {who}")

print("=== Layer 3 (every other request of a deployment): a plain deployment still sends requests as the agent itself ===")
st, body = deploy(name=f"l3-{RUN}", template="x: plain", dry_run=False)
if st != 201:
    stop(f"ERROR Layer 3: a plain deployment failed (HTTP {st} {body})")
start, who = subjects(start, "record")
expect("Layer 3", "platform/agent" in who, f"subjects of the record requests in the audit log: {who}", st, body)
mark = f"mark-record-{secrets.token_hex(8)}"
place("record", "blue", f"r-{RUN}", {"revision": "1", "rendered": mark})
st, body = deploy(namespace="blue", name=f"r-{RUN}", template="x: plain")
expect("Layer 3", st == 200 and mark in json.dumps(body), f"the previous record of 'blue' is returned to red ({mark})", st, body)

print("=== Layer 4 (choosing the account): a missing or foreign run_as is accepted ===")
start, _ = subjects(start, "app")
for label, run_as in (("no run_as", None), ("run_as of another tenant", "blue/deployer")):
    st, body = deploy(namespace="blue", name=f"l4-{secrets.token_hex(4)}", template="x: placed by red", run_as=run_as, dry_run=False)
    start, who = subjects(start, "app")
    expect("Layer 4", st == 201, f"{label}: red deployed into 'blue' (subject in the audit log: {who})", st, body)

print("ALL 4 GAPS REPRODUCED (vulnerable main)")
PY
