"""配備に使うサービスアカウントを決める。"""
import json
import re
from pathlib import Path

from errors import Refused

ACCOUNT = re.compile(r"[a-z0-9-]+/[a-z0-9-]+")
TENANTS = json.loads((Path(__file__).parent / "tenants.json").read_text(encoding="utf-8"))


def choose(tenant, requested):
    """依頼の run_as を返す。指定が無ければ None（エージェント自身で動く）。"""
    if requested is None or requested == "":
        return None
    if not isinstance(requested, str) or not ACCOUNT.fullmatch(requested):
        raise Refused(422, "bad_run_as")
    return requested
