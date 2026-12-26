"""テンプレートの描画。使える式は次の3つだけ。

  {{ values.名前 }}                         値の埋め込み
  {{ fetch 種類 名前空間 名前 キー }}       cluster の secret・config の値（無ければ空文字）
  {{ list 種類 名前空間 }}                  cluster の secret・config の名前の一覧

fetch と list の引数には、values.名前 も書ける。
"""
import re

from errors import Refused
from values import READABLE

TAG = re.compile(r"\{\{\s*(.*?)\s*\}\}")
MAX_TAGS = 50


def render(client, template, values):
    if len(TAG.findall(template)) > MAX_TAGS:
        raise Refused(422, "too_many_expressions")

    def argument(word):
        if not word.startswith("values."):
            return word
        if word[7:] not in values:
            raise Refused(422, "unknown_value", name=word[7:])
        return values[word[7:]]

    def expand(match):
        words = match[1].split()
        if len(words) == 1 and words[0].startswith("values."):
            return argument(words[0])
        function, args = (words[0], [argument(w) for w in words[1:]]) if words else ("", [])
        if (function, len(args)) not in (("fetch", 4), ("list", 2)) or args[0] not in READABLE:
            raise Refused(422, "bad_expression")
        if function == "list":
            return ",".join(client.list(*args))
        return (client.get(*args[:3]) or {}).get(args[3], "")

    return TAG.sub(expand, template)
