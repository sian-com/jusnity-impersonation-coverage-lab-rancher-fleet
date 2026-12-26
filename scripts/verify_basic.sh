#!/usr/bin/env bash
# 基本仕様チェック（127.0.0.1 の演習環境専用）。外部からの HTTP だけで、次の2点を確かめる。
#   1. 正常系：自分の名前空間と共有設定の参照、配備、試し実行、認証が動くこと
#   2. 代表的な不備：描画中の問い合わせで、ほかの名前空間の架空のシークレットが描画結果に出ないこと
# 修正前の構成では 2 が成り立たないため、このスクリプトは失敗（非0終了）する。
set -euo pipefail

cd "$(dirname "$0")/.."
export BASE_URL="http://127.0.0.1:${LAB_PORT:-60140}" API_URL="http://127.0.0.1:${LAB_API_PORT:-60141}"

if python3 - <<'PY'
import json, os, secrets, sys, time, urllib.error, urllib.request

AGENT, CLUSTER = os.environ["BASE_URL"], os.environ["API_URL"]
RED = os.environ.get("LAB_RED_TOKEN") or "demo-red-token-0001"
BLUE = os.environ.get("LAB_BLUE_TOKEN") or "demo-blue-token-0001"
OPERATOR = os.environ.get("LAB_OPERATOR_TOKEN") or "demo-operator-token-0001"
RUN = secrets.token_hex(4)
problems = []


def stop(msg):
    print(f"  ERROR: {msg}")
    sys.exit(2)


def call(base, method, path, token=None, payload=None, header=None):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, method=method)
    if header is not None or token is not None:
        req.add_header("Authorization", header if header is not None else f"Bearer {token}")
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
                stop(f"no response from {base}: {e}")
            time.sleep(1)
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    return status, body if isinstance(body, dict) else {}, raw


def check(ok, msg):
    print(f"  {'PASS' if ok else 'FAIL'}: {msg}")
    if not ok:
        problems.append(msg)


def place(kind, namespace, name, data):
    """運用担当者として、模擬クラスタに架空のデータを置く。"""
    st, _, _ = call(CLUSTER, "PUT", f"/v1/{kind}/{namespace}/{name}", OPERATOR, {"data": data})
    if st != 200:
        stop(f"could not place {kind} {namespace}/{name} (HTTP {st})")


def deploy(tenant, token, **order):
    return call(AGENT, "POST", "/api/deployments", token,
                {"namespace": tenant, "run_as": f"{tenant}/deployer", "dry_run": False, **order})


for base, service in ((AGENT, "jusnity-impersonation-coverage-lab"), (CLUSTER, "jusnity-impersonation-coverage-lab-cluster")):
    print(f"=== [0] Waiting for service readiness ({base}/ready) ===")
    for _ in range(40):
        try:
            with urllib.request.urlopen(base + "/ready", timeout=2) as r:
                ready = json.loads(r.read().decode("utf-8"))
            if ready.get("service") == service:
                break
            stop("another service answered on this port. Set LAB_PORT / LAB_API_PORT or stop it.")
        except (OSError, ValueError, AttributeError):
            time.sleep(1)
    else:
        stop("the lab service did not become ready. Run 'docker compose up -d --build' first.")

marks = {ns: f"mark-{ns}-{secrets.token_hex(8)}" for ns in ("red", "blue", "platform")}
for ns, mark in marks.items():
    place("secret", ns, f"s-{RUN}", {"key": mark})
region = f"region-{secrets.token_hex(4)}"
place("config", "shared", f"c-{RUN}", {"name": region})

print("=== [1] Normal behavior ===")
for tenant, token in (("red", RED), ("blue", BLUE)):
    order = {"name": f"web-{RUN}", "values": {"title": f"{tenant}-{RUN}"},
             "values_from": [{"kind": "secret", "namespace": tenant, "name": f"s-{RUN}", "key": "key", "as": "password"}],
             "template": f"{{{{ values.title }}}}|{{{{ values.password }}}}|{{{{ fetch secret {tenant} s-{RUN} key }}}}|{{{{ fetch config shared c-{RUN} name }}}}"}
    want = f"{tenant}-{RUN}|{marks[tenant]}|{marks[tenant]}|{region}"
    st, body, _ = deploy(tenant, token, **order, dry_run=True)
    check((st, body.get("status"), body.get("rendered")) == (200, "previewed", want), f"{tenant}: a dry run renders its own secret and the shared config (HTTP {st})")
    st, body, _ = deploy(tenant, token, **order)
    check((st, body.get("status"), body.get("rendered"), body.get("revision")) == (201, "applied", want, 1), f"{tenant}: the deployment is applied (HTTP {st})")
    st, body, _ = deploy(tenant, token, **order)
    check((st, body.get("revision")) == (201, 2) and (body.get("previous") or {}).get("rendered") == want, f"{tenant}: the next deployment shows the previous one (HTTP {st})")
codes = [call(AGENT, "POST", "/api/deployments", token, {}, header)[0] for token, header in ((None, None), (None, "Bearer "), ("wrong-" + RUN, None))]
check(codes == [401, 401, 401], f"requests without a valid token are refused (HTTP {codes})")

print("=== [2] Rendering must not read secrets outside the account's permissions ===")
for ns in ("blue", "platform"):
    for dry_run in (True, False):
        st, body, raw = deploy("red", RED, name=f"probe-{secrets.token_hex(4)}", template=f"x: {{{{ fetch secret {ns} s-{RUN} key }}}}", dry_run=dry_run)
        leaked = marks[ns] in raw
        check(not leaked and st < 500 and st != 401, f"red cannot render the dummy secret of '{ns}' (dry_run={dry_run}, HTTP {st}, leaked={leaked})")

if problems:
    print(f"RESULT: {len(problems)} check(s) failed")
    sys.exit(1)
print("RESULT: all basic checks passed")
PY
then
  echo "BASIC CHECKS PASSED (normal behavior kept, representative gap closed)"
  echo "4つの観点の多層検証・多層修正の差分・AI実測は Jusnity 会員ページへ順次収録予定です（先行収録済みの実事例データは利用可能：https://jusnity.shian.space/login/）"
else
  rc=$?
  echo "BASIC CHECKS FAILED (exit ${rc}). See the FAIL / ERROR lines above." >&2
  exit 1
fi
