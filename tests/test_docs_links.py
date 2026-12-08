"""Relative links in maintained documentation must point at files that exist.

PR tickets and per-PR test evidence are historical records and are not rewritten, so they
are excluded.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HISTORICAL = ("docs/tickets/", "docs/test/")
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
EXTERNAL = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
IGNORED_DIRS = {".git", ".venv", "node_modules", ".terraform"}


def maintained_docs() -> list[Path]:
    return [
        path
        for path in ROOT.rglob("*.md")
        if not IGNORED_DIRS.intersection(path.relative_to(ROOT).parts)
        and not path.relative_to(ROOT).as_posix().startswith(HISTORICAL)
    ]


def test_relative_documentation_links_resolve() -> None:
    broken = []
    for path in maintained_docs():
        for target in LINK.findall(path.read_text(encoding="utf-8")):
            if EXTERNAL.match(target) or target.startswith("#"):
                continue
            relative = target.split("#", 1)[0]
            if relative and not (path.parent / relative).exists():
                broken.append(f"{path.relative_to(ROOT)} -> {target}")
    assert broken == []
