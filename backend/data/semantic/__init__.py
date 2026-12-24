"""Loads model.yaml: the business semantic layer (tables, columns, meanings, joins, metrics, synonyms).

One source for the allow-list (loans/query.py, the sqlgen validator) and for what the model is told
(sqlgen schema prompt, builder tool descriptions). Edit model.yaml, not Python, to change them.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

PATH = Path(__file__).with_name("model.yaml")
TYPES = {"number", "string", "date", "boolean"}


class SemanticModelError(ValueError):
    pass


def _parse_columns(table: str, spec: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for col, c in (spec.get("columns") or {}).items():
        c = {"type": c} if isinstance(c, str) else dict(c)
        if c.get("type") not in TYPES:
            raise SemanticModelError(f"{table}.{col}: type must be one of {sorted(TYPES)}")
        if c.get("aggregatable") and c["type"] != "number":
            raise SemanticModelError(f"{table}.{col}: only number columns can be aggregatable")
        out[col] = c
    return out


class SemanticModel:
    def __init__(self, raw: dict[str, Any]) -> None:
        self.columns: dict[str, dict[str, dict[str, Any]]] = {}
        self.table_desc: dict[str, str] = {}
        for table, spec in (raw.get("tables") or {}).items():
            self.table_desc[table] = spec.get("desc", "")
            self.columns[table] = _parse_columns(table, spec)
        if not self.columns:
            raise SemanticModelError("model.yaml has no tables")
        self.table_order = list(self.columns)
        self.base_table = self.table_order[0]
        self.joins = list(raw.get("joins") or [])
        for j in self.joins:
            for end in (j["child"], j["parent"]):
                t, _, c = end.partition(".")
                if c not in self.columns.get(t, {}):
                    raise SemanticModelError(f"join refers to unknown column {end}")
        # Reporting tables (warehouse slice: gold./reporting./bronze.). Read ONLY by sqlgen: the builder and
        # `columns`/`schema` above never see them. Keys are schema-qualified, e.g. "gold.purchased_loan".
        self.report_columns: dict[str, dict[str, dict[str, Any]]] = {}
        self.report_desc: dict[str, str] = {}
        for table, spec in (raw.get("report_tables") or {}).items():
            if "." not in table:
                raise SemanticModelError(f"report table {table!r} must be schema-qualified (e.g. gold.{table})")
            self.report_desc[table] = spec.get("desc", "")
            self.report_columns[table] = _parse_columns(table, spec)
        self.report_notes = list(raw.get("report_notes") or [])
        self.metrics = list(raw.get("metrics") or [])
        self.synonyms = list(raw.get("synonyms") or [])

    @property
    def schema(self) -> dict[str, dict[str, str]]:
        """{table: {column: type}}, the allow-list."""
        return {t: {c: spec["type"] for c, spec in cols.items()} for t, cols in self.columns.items()}

    @property
    def report_schema(self) -> dict[str, dict[str, str]]:
        """{'gold.table': {column: type}}: reporting tables, for the sqlgen validator only."""
        return {t: {c: spec["type"] for c, spec in cols.items()} for t, cols in self.report_columns.items()}

    @property
    def aggregatable(self) -> list[str]:
        """'table.column' fields that SUM/AVG/MIN/MAX may be applied to."""
        return [f"{t}.{c}" for t, cols in self.columns.items() for c, s in cols.items() if s.get("aggregatable")]

    def note(self, table: str, column: str, report: bool = False) -> str:
        """One line of meaning for a column: description and example values, '' if there is neither."""
        spec = (self.report_columns if report else self.columns)[table][column]
        parts = [spec["desc"]] if spec.get("desc") else []
        if spec.get("examples"):
            parts.append("e.g. " + ", ".join(repr(e) for e in spec["examples"]))
        return "; ".join(parts)

    def glossary(self) -> str:
        """Compact 'table.column: meaning' lines for columns that have one (used in tool descriptions)."""
        return "\n".join(
            f"{t}.{c}: {n}" for t, cols in self.columns.items() for c in cols if (n := self.note(t, c))
        )

    def schema_prompt(self) -> str:
        """Tables, columns, meanings, joins, metrics and synonyms as text for the SQL-writing model."""
        lines: list[str] = []
        for table, cols in self.columns.items():
            lines.append(f"TABLE {table} (" + (f"-- {self.table_desc[table]}" if self.table_desc[table] else ""))
            for col, spec in cols.items():
                n = self.note(table, col)
                lines.append(f"  {col} {spec['type']}" + (f"  -- {n}" if n else ""))
            lines.append(")")
        if self.report_columns:
            lines.append("REPORTING TABLES (schema-qualified, use the name exactly as written):")
            for table, cols in self.report_columns.items():
                lines.append(f"TABLE {table} (" + (f"-- {self.report_desc[table]}" if self.report_desc[table] else ""))
                for col, spec in cols.items():
                    n = self.note(table, col, report=True)
                    lines.append(f"  {col} {spec['type']}" + (f"  -- {n}" if n else ""))
                lines.append(")")
            lines += [f"NOTE: {n}" for n in self.report_notes]
        lines.append("JOINS: " + " ; ".join(f"{j['child']} = {j['parent']}" for j in self.joins))
        if self.metrics:
            lines.append("METRICS: " + " ; ".join(f"{m['name']} = {m['sql']} ({m['desc']})" for m in self.metrics))
        if self.synonyms:
            lines.append("WORDING: " + " ; ".join(f"\"{s['phrase']}\" -> {s['means']}" for s in self.synonyms))
        return "\n".join(lines)


@lru_cache(maxsize=1)
def load() -> SemanticModel:
    return SemanticModel(yaml.safe_load(PATH.read_text(encoding="utf-8")))


__all__ = ["SemanticModel", "SemanticModelError", "load"]
