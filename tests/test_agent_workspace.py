"""The agent backlog lists open work only; history lives in docs/status/."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKLOG = (ROOT / "CODEX_BACKLOG.md").read_text(encoding="utf-8")


def test_backlog_holds_open_items_only() -> None:
    assert "- [x]" not in BACKLOG, "move completed items to docs/status/completed-backlog.md"
    assert re.search(r"^- \[ \]", BACKLOG, re.MULTILINE)


def test_backlog_has_no_status_snapshots() -> None:
    assert not re.search(r"^#+ .*(status snapshot|snapshot —)", BACKLOG, re.IGNORECASE | re.MULTILINE), (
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


def test_status_report_runs_without_project_dependencies() -> None:
    # A fresh checkout has no virtualenv; the backlog's status command must still work.
    import subprocess
    import sys

    code = (
        "import runpy, sys; sys.modules['pydantic'] = None; "
        "sys.argv = ['nova_run_corpus.py', '--report']; "
        "runpy.run_path('scripts/nova_run_corpus.py', run_name='__main__')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert "produced a validated proposal" in result.stdout
