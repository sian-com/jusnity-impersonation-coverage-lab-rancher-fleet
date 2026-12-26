"""配備の処理：値の解決 → 前回の配備記録の読み取り → 描画 → 適用 → 配備記録の書き込み。"""
import identity
from cluster_client import ClusterClient
from render import render
from values import resolve


def deploy(tenant, order):
    namespace, name = order["namespace"], order["name"]
    own = ClusterClient()
    run_as = identity.choose(tenant, order["run_as"])
    acting = own.acting_as(run_as) if run_as else own

    values = resolve(own, namespace, order["values"], order["values_from"])
    previous = own.get("record", namespace, name)
    rendered = render(own, order["template"], values)
    revision = int(previous["revision"]) + 1 if previous else 1

    if not order["dry_run"]:
        acting.apply("app", namespace, name, {"manifest": rendered})
        own.apply("record", namespace, name, {"revision": str(revision), "rendered": rendered})
    return {
        "status": "previewed" if order["dry_run"] else "applied",
        "namespace": namespace,
        "name": name,
        "run_as": run_as,
        "revision": revision,
        "rendered": rendered,
        "previous": {"revision": int(previous["revision"]), "rendered": previous["rendered"]} if previous else None,
    }
