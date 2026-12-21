import json
import subprocess
import sys

import pytest

from fancy_tree.facts import inspect_source


def test_nested_calls_and_member_access_keep_scope_and_utf8_offsets():
    src = """// café 🌳
export const run = (store: Store) => async () => {
  store.total += source.count;
  store.enabled = true;
  return rows.map(row => store.save(row?.id));
}"""
    out = inspect_source("jobs.ts", src)
    assert out["status"] == "success"
    facts = out["facts"]
    assert [(f["target"], f["kind"]) for f in facts] == [
        ("store.total", "readwrite"), ("source.count", "read"),
        ("store.enabled", "write"), ("rows.map", "call"),
        ("store.save", "call"), ("row?.id", "read"),
    ]
    assert facts[-1]["scope"] == ["run", "<anonymous>", "<anonymous>"]
    assert facts[-1]["line"] == 5
    for f in facts:
        assert src.encode()[f["start"]:f["end"]].decode() == f["target"]


@pytest.mark.parametrize("name", ["job.mjs", "job.ts", "job.tsx"])
def test_member_access_and_method_scopes(name):
    facts = inspect_source(name, 'class A { go() { this.items[0]++; this["send"]() } }')["facts"]
    assert [(f["kind"], f["target"]) for f in facts] == [
        ("readwrite", "this.items[0]"), ("read", "this.items"), ("call", 'this["send"]')
    ]
    assert facts[0]["scope"] == ["A", "go"]


def test_stream_separates_parse_failures_from_empty_files():
    inputs = [("a.tsx", "const Card = () => <i>{row.title}</i>"),
              ("b.ts", "function broken("), ("c.ts", ""), ("d.py", "")]
    data = "".join(json.dumps(dict(path=p, source=s)) + "\n" for p, s in inputs)
    result = subprocess.run([sys.executable, "-m", "fancy_tree.facts"],
                            input=data, capture_output=True, text=True, check=True)
    records = [json.loads(line) for line in result.stdout.splitlines()]
    assert [r["path"] for r in records] == [p for p, _ in inputs]
    assert [r["status"] for r in records] == ["success", "recovered", "success", "unsupported"]
    assert records[0]["facts"][0]["target"] == "row.title"
    assert records[0]["version"] == 1
