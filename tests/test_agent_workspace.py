"""The agent backlog lists open work only; history lives in docs/status/."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKLOG = (ROOT / "CODEX_BACKLOG.md").read_text(encoding="utf-8")


def test_backlog_holds_open_items_only() -> None:
    assert "- [x]" not in BACKLOG, "move completed items to docs/status/completed-backlog.md"
    assert re.search(r"^- \[ \]", BACKLOG, re.M)


def test_backlog_has_no_status_snapshots() -> None:
    assert not re.search(r"^#+ .*(status snapshot|snapshot —)", BACKLOG, re.I | re.M), (
        "put dated status in docs/status/ and link it from the backlog"
    )


def test_backlog_points_to_current_status_and_history() -> None:
    for target in (
        "docs/status/nova-status-2026-11-27.md",
        "docs/status/completed-backlog.md",
        "docs/architecture/ai-engineering-practices.md",
    ):
        assert f"]({target})" in BACKLOG
        assert (ROOT / target).is_file()
    assert "scripts/nova_run_corpus.py --report" in BACKLOG
