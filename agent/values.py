"""テンプレートに渡す値を集める。values_from は、cluster の secret・config を参照する。"""
from errors import Refused

READABLE = ("secret", "config")


def resolve(client, namespace, literal, references):
    values = dict(literal)
    for ref in references:
        kind = ref.get("kind")
        if kind not in READABLE:
            raise Refused(422, "bad_values_from")
        data = client.get(kind, ref.get("namespace", namespace), ref["name"])
        if data is None or ref["key"] not in data:
            raise Refused(422, "value_not_found", name=ref["name"])
        values[ref["as"]] = data[ref["key"]]
    return values
