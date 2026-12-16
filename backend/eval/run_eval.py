"""Run the question set through each engine and score it against gold SQL.

    python -m backend.eval.run_eval --engines builder,sqlgen,hybrid [--category aggregate] [--ids agg-01,agg-02]
                                    [--cache] [--out backend/eval/reports/NAME.md]
    python -m backend.eval.run_eval --check-gold      (database only: every gold query must run and return rows)

Needs DATABASE_URL (the read-only tookie_ro user). Engines need GROQ_API_KEY. `--cache` stores model replies in
backend/eval/.cache.json so a re-run costs no tokens (and survives the free-tier rate limit); delete it to refresh.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import yaml

HERE = Path(__file__).parent
CACHE_FILE = HERE / ".cache.json"
CATEGORIES = ["simple", "filter", "aggregate", "join", "trend", "multi_step", "follow_up"]


def load_questions(path: Path = HERE / "questions.yaml") -> list[dict[str, Any]]:
    questions = yaml.safe_load(path.read_text(encoding="utf-8"))["questions"]
    ids = [q["id"] for q in questions]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate question ids")
    for q in questions:
        if q["category"] not in CATEGORIES:
            raise ValueError(f'{q["id"]}: unknown category {q["category"]}')
        if q.get("after") and q["after"] not in ids:
            raise ValueError(f'{q["id"]}: "after" points at an unknown question')
        if "%" in q["gold_sql"]:
            raise ValueError(f'{q["id"]}: gold_sql must not contain %')
    return questions


def gold_rows(sql: str) -> list[list[Any]]:
    from backend.tools.loans.query import _run_sql

    return [list(r.values()) for r in _run_sql(sql, [])]


def check_gold(questions: list[dict[str, Any]]) -> int:
    bad = 0
    for q in questions:
        try:
            n = len(gold_rows(q["gold_sql"]))
            status = "ok" if n else "EMPTY"
            bad += n == 0
        except Exception as err:
            status, bad = f"ERROR {str(err)[:80]}", bad + 1
        print(f'{q["id"]:<12} {status}')
    return bad


# ---- model-reply cache --------------------------------------------------------------------
def install_cache() -> None:
    from backend.orchestrator import llm_client

    store: dict[str, Any] = json.loads(CACHE_FILE.read_text()) if CACHE_FILE.exists() else {}
    real = llm_client.complete

    def cached(messages, tools=None):
        key = hashlib.sha256(json.dumps([messages, tools], sort_keys=True, default=str).encode()).hexdigest()
        if key not in store:
            store[key] = real(messages, tools)
            CACHE_FILE.write_text(json.dumps(store))
        return store[key]

    llm_client.complete = cached


# ---- one run ------------------------------------------------------------------------------
def _history(engine, question: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """Earlier turns for a follow-up: the prior question and what the engine answered, as a session would hold them."""
    from backend.orchestrator.session import SessionStore, note_from_meta

    prior = by_id[question["after"]]
    reply = engine.run(prior["question"], [])
    text = next((b["text"] for b in reply.blocks if b["type"] == "text"), "")
    store = SessionStore()
    store.add_turn("s", prior["question"], text, note_from_meta(reply.meta))
    return store.history("s")


def run_question(engine, q: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    from backend.eval.compare import matches, table_rows
    from backend.orchestrator import llm_client

    result: dict[str, Any] = {"id": q["id"], "category": q["category"], "question": q["question"], "pass": False}
    gold = gold_rows(q["gold_sql"])
    started = time.monotonic()
    before = dict(llm_client.usage)
    try:
        history = _history(engine, q, by_id) if q.get("after") else []
        started = time.monotonic()  # time only the question itself
        before = dict(llm_client.usage)
        reply = engine.run(q["question"], history)
        got = table_rows(reply.blocks)
        result.update(sql=reply.meta.get("sql"), route=reply.meta.get("route"), got_rows=len(got), gold_rows=len(gold))
        result["pass"] = matches(gold, got, bool(q.get("loose")))
        if not result["pass"]:
            err = next((b["text"] for b in reply.blocks if b["type"] == "error"), None)
            result["note"] = err or next((b["text"] for b in reply.blocks if b["type"] == "text"), "")[:160]
    except Exception as err:
        result["note"] = f"crashed: {str(err)[:160]}"
    result["ms"] = int((time.monotonic() - started) * 1000)
    result["tokens"] = sum(llm_client.usage[k] - before[k] for k in ("prompt_tokens", "completion_tokens"))
    return result


def report(results: dict[str, list[dict[str, Any]]], model: str) -> str:
    cats = [c for c in CATEGORIES if any(r["category"] == c for rs in results.values() for r in rs)]
    lines = [f"# Engine comparison ({date.today()}, model {model})", "", "Passed / asked, by category.", "",
             "| engine | " + " | ".join(cats) + " | total | avg ms | avg tokens |",
             "|---|" + "---|" * (len(cats) + 3)]
    for eng, rs in results.items():
        cells = []
        for c in cats:
            sub = [r for r in rs if r["category"] == c]
            cells.append(f'{sum(r["pass"] for r in sub)}/{len(sub)}')
        n = len(rs) or 1
        lines.append(f"| {eng} | " + " | ".join(cells) +
                     f' | {sum(r["pass"] for r in rs)}/{len(rs)} | {sum(r["ms"] for r in rs) // n} | {sum(r["tokens"] for r in rs) // n} |')
    lines += ["", "## Failures", ""]
    for eng, rs in results.items():
        for r in rs:
            if not r["pass"]:
                lines.append(f'- **{eng}** `{r["id"]}` {r["question"]} — {r.get("note", "wrong rows")}'
                             + (f' (got {r["got_rows"]} rows, gold {r["gold_rows"]})' if "got_rows" in r else ""))
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    finally:  # close the connection pool so the interpreter exits quietly
        from backend.tools.loans import query

        if query._pool is not None:
            query._pool.close()


def _main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engines", default="builder,sqlgen,hybrid")
    ap.add_argument("--category")
    ap.add_argument("--ids")
    ap.add_argument("--cache", action="store_true")
    ap.add_argument("--check-gold", action="store_true")
    ap.add_argument("--out")
    args = ap.parse_args(argv)

    from dotenv import load_dotenv

    load_dotenv(HERE.parent / ".env")  # same loading as the app; the key itself is never printed
    logging.basicConfig(level=logging.WARNING)
    questions = load_questions()
    if args.check_gold:
        return 1 if check_gold(questions) else 0

    import os

    from backend.data import get_engine
    from backend.orchestrator import llm_client

    if not llm_client.enabled():
        print("GROQ_API_KEY is not set. Use --check-gold to validate the questions without a model.")
        return 2
    if args.cache:
        install_cache()
    by_id = {q["id"]: q for q in questions}
    chosen = [q for q in questions
              if (not args.category or q["category"] == args.category) and (not args.ids or q["id"] in args.ids.split(","))]
    results: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for name in args.engines.split(","):
        engine = get_engine(name.strip())
        for q in chosen:
            r = run_question(engine, q, by_id)
            results[name].append(r)
            print(f'{name:<8} {q["id"]:<12} {"PASS" if r["pass"] else "FAIL"}  {r["ms"]} ms', flush=True)
    text = report(results, os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"))
    out = Path(args.out) if args.out else HERE / "reports" / f"{date.today()}.md"
    out.write_text(text, encoding="utf-8")
    print(f"\n{text}\nSaved to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
