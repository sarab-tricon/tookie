"""Loads the published docs in knowledge/docs/*.md and splits them by section.

Each doc file starts with front matter (doc, url, last_updated) and uses "## " headings for sections.
Every section keeps its doc name, URL and last-updated date so answers can cite them.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DOCS_DIR = Path(__file__).parent / "docs"


@dataclass(frozen=True)
class Section:
    doc: str
    section: str
    last_updated: str
    url: str
    text: str


def _parse(path: Path) -> list[Section]:
    raw = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {}
    body = raw
    if raw.startswith("---"):
        _, head, body = raw.split("---", 2)
        for line in head.strip().splitlines():
            key, _, value = line.partition(":")
            meta[key.strip()] = value.strip()
    sections: list[Section] = []
    title: str | None = None
    lines: list[str] = []

    def flush() -> None:
        if title and "\n".join(lines).strip():
            sections.append(Section(meta["doc"], title, meta["last_updated"], meta.get("url", ""), "\n".join(lines).strip()))

    for line in body.splitlines():
        if line.startswith("## "):
            flush()
            title, lines = line[3:].strip(), []
        else:
            lines.append(line)
    flush()
    return sections


@lru_cache(maxsize=1)
def load_sections() -> tuple[Section, ...]:
    out: list[Section] = []
    for path in sorted(DOCS_DIR.glob("*.md")):
        out.extend(_parse(path))
    return tuple(out)


def reload_sections() -> int:
    """Clear the cached sections and reload from disk; returns total section count."""
    load_sections.cache_clear()
    return len(load_sections())
