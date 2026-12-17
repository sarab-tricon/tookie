"""Run the knowledge-base test questions:  python -m backend.knowledge   (or pass a question to ask it)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import search_docs

QUESTIONS = Path(__file__).parent / "questions.json"


def evaluate() -> int:
    data = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    failures = 0
    for item in data["answerable"]:
        res = search_docs(item["q"])
        got = [(s["docName"], s["section"]) for s in res["sources"]]
        ok = res["answered"] and (item["doc"], item["section"]) in got
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  answerable    {item['q']}" + ("" if ok else f"\n        expected {item['section']!r}, got {got}"))
    for q in data["unanswerable"]:
        res = search_docs(q)
        ok = not res["answered"] and not res["sources"]
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  unanswerable  {q}" + ("" if ok else f"\n        wrongly answered from {[s['section'] for s in res['sources']]}"))
    for item in data.get("ambiguous_product", []):
        res = search_docs(item["q"])
        got = {s["docName"] for s in res["sources"]}
        ok = res["answered"] and got == set(item["docs"])
        failures += not ok
        print(f"{'PASS' if ok else 'FAIL'}  ambiguous     {item['q']}" + ("" if ok else f"\n        expected sources {item['docs']}, got {sorted(got)}"))
    total = len(data["answerable"]) + len(data["unanswerable"]) + len(data.get("ambiguous_product", []))
    print(f"\n{total - failures}/{total} passed (mode: {search_docs('x')['mode']})")
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(search_docs(" ".join(sys.argv[1:])), indent=2))
    else:
        sys.exit(evaluate())
