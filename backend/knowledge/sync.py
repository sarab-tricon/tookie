"""Automated Knowledge Base sync from Confluence REST API and/or a local rules folder.

Usage:
  python -m backend.knowledge.sync --dry-run
  python -m backend.knowledge.sync --page-ids 12345,67890
  python -m backend.knowledge.sync --rules-dir ../tc-rules-knowledge-base/docs

Environment variables:
  CONFLUENCE_BASE_URL   e.g. https://toorakcapital.atlassian.net/wiki
  CONFLUENCE_EMAIL      Atlassian account email (for Basic auth; omit for Bearer token)
  CONFLUENCE_API_TOKEN  API token or PAT
  CONFLUENCE_PAGE_IDS   Comma-separated Confluence page IDs to sync
  RULES_SYNC_DIR        Optional local directory of markdown rules docs to sync
"""

from __future__ import annotations

import argparse
import os
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

from .store import DOCS_DIR, reload_sections


class _ConfluenceHTMLToMarkdown(HTMLParser):
    """Lightweight HTML -> Markdown converter producing '## ' sections for knowledge/store.py."""

    def __init__(self) -> None:
        super().__init__()
        self._parts: list[str] = []
        self._skip = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._skip = True
        elif t in ("h1", "h2", "h3", "h4"):
            self._parts.append("\n\n## ")
        elif t == "li":
            self._parts.append("\n- ")
        elif t in ("p", "tr", "div", "br"):
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._skip = False
        elif t in ("h1", "h2", "h3", "h4", "p", "table", "ul", "ol"):
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        text = re.sub(r"\s+", " ", data)
        if text.strip():
            self._parts.append(text.strip() + " ")

    def markdown(self) -> str:
        raw = "".join(self._parts)
        raw = re.sub(r"[ \t]+\n", "\n", raw)
        raw = re.sub(r"\n{3,}", "\n\n", raw)
        return raw.strip()


def html_to_markdown(html: str, default_section: str = "Overview") -> str:
    parser = _ConfluenceHTMLToMarkdown()
    parser.feed(html or "")
    md = parser.markdown()
    if md and not md.startswith("## "):
        md = f"## {default_section}\n{md}"
    return md


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "doc"


def format_doc(title: str, url: str, last_updated: str, body: str) -> str:
    return f"---\ndoc: {title}\nurl: {url}\nlast_updated: {last_updated}\n---\n\n{body.strip()}\n"


def fetch_confluence_page(base_url: str, page_id: str, token: str, email: str | None = None) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/rest/api/content/{page_id}"
    params = {"expand": "body.storage,version"}
    if email:
        res = httpx.get(url, params=params, auth=(email, token), timeout=30)
    else:
        res = httpx.get(url, params=params, headers={"Authorization": f"Bearer {token}"}, timeout=30)
    res.raise_for_status()
    return res.json()


def sync_confluence(
    base_url: str,
    page_ids: list[str],
    token: str,
    email: str | None = None,
    docs_dir: Path = DOCS_DIR,
    dry_run: bool = False,
) -> list[Path]:
    written: list[Path] = []
    for pid in page_ids:
        data = fetch_confluence_page(base_url, pid, token, email)
        title = data.get("title", f"Page {pid}")
        when = (data.get("version") or {}).get("when", "")[:10] or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        webui = ((data.get("_links") or {}).get("webui") or f"/pages/viewpage.action?pageId={pid}").lstrip("/")
        page_url = f"{base_url.rstrip('/')}/{webui}"
        html = ((data.get("body") or {}).get("storage") or {}).get("value", "")
        md = html_to_markdown(html, default_section=title)
        out_path = docs_dir / f"{_slug(title)}.md"
        if not dry_run:
            out_path.write_text(format_doc(title, page_url, when, md), encoding="utf-8")
        written.append(out_path)
    return written


def sync_rules_dir(source_dir: Path, docs_dir: Path = DOCS_DIR, dry_run: bool = False) -> list[Path]:
    written: list[Path] = []
    if not source_dir.exists():
        raise FileNotFoundError(f"Rules directory not found: {source_dir}")
    for src in sorted(source_dir.glob("*.md")):
        raw = src.read_text(encoding="utf-8")
        if not raw.startswith("---"):
            mtime = datetime.fromtimestamp(src.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d")
            title = src.stem.replace("-", " ").title()
            body = raw if "## " in raw else f"## {title}\n{raw}"
            raw = format_doc(title, str(src), mtime, body)
        out_path = docs_dir / src.name
        if not dry_run:
            out_path.write_text(raw, encoding="utf-8")
        written.append(out_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync Tookie knowledge base docs.")
    parser.add_argument("--page-ids", help="Comma-separated Confluence page IDs (default: CONFLUENCE_PAGE_IDS)")
    parser.add_argument("--rules-dir", help="Local markdown rules directory (default: RULES_SYNC_DIR)")
    parser.add_argument("--dry-run", action="store_true", help="Print what would be synced without writing files")
    args = parser.parse_args(argv)

    total = 0
    page_ids_raw = args.page_ids or os.environ.get("CONFLUENCE_PAGE_IDS", "")
    page_ids = [p.strip() for p in page_ids_raw.split(",") if p.strip()]
    if page_ids:
        base_url = os.environ.get("CONFLUENCE_BASE_URL", "").strip()
        token = os.environ.get("CONFLUENCE_API_TOKEN", "").strip()
        email = os.environ.get("CONFLUENCE_EMAIL", "").strip() or None
        if not base_url or not token:
            raise SystemExit("CONFLUENCE_BASE_URL and CONFLUENCE_API_TOKEN are required when syncing Confluence pages.")
        paths = sync_confluence(base_url, page_ids, token, email, dry_run=args.dry_run)
        for p in paths:
            print(f"[confluence] {'would write' if args.dry_run else 'synced'} {p.name}")
        total += len(paths)

    rules_dir_raw = args.rules_dir or os.environ.get("RULES_SYNC_DIR", "").strip()
    if rules_dir_raw:
        paths = sync_rules_dir(Path(rules_dir_raw), dry_run=args.dry_run)
        for p in paths:
            print(f"[rules] {'would write' if args.dry_run else 'synced'} {p.name}")
        total += len(paths)

    if total == 0:
        print("Nothing to sync. Set CONFLUENCE_PAGE_IDS or RULES_SYNC_DIR (or pass --page-ids / --rules-dir).")
        return 0

    if not args.dry_run:
        count = reload_sections()
        print(f"Reloaded knowledge base ({count} sections).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
