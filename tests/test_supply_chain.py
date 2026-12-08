"""Supply-chain guards: pinned Actions and installs that come only from uv.lock."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.y*ml"))
USES = re.compile(r"^\s*-?\s*uses:\s*(\S+)", re.MULTILINE)
COMMIT_PIN = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")
IMAGE_PIN = re.compile(r"^docker://\S+@sha256:[0-9a-f]{64}$")


def test_every_workflow_action_is_pinned_to_an_immutable_reference() -> None:
    assert WORKFLOWS
    unpinned = [
        f"{path.name}: {ref}"
        for path in WORKFLOWS
        for ref in USES.findall(path.read_text(encoding="utf-8"))
        if not (COMMIT_PIN.match(ref) or IMAGE_PIN.match(ref) or ref.startswith("./"))
    ]
    assert unpinned == []


def test_dependabot_keeps_actions_and_locked_dependencies_current() -> None:
    config = (ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    for ecosystem in ("github-actions", "uv", "docker"):
        assert f"package-ecosystem: {ecosystem}" in config


def test_developer_and_ci_installs_use_the_lockfile() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "sync --locked --extra dev" in makefile
    assert "pip install -e" not in makefile


def test_runtime_packages_install_only_hash_checked_locked_dependencies() -> None:
    lambda_build = (ROOT / "scripts" / "build_lambda_packages.sh").read_text(encoding="utf-8")
    dockerfile = (ROOT / "apps" / "api" / "Dockerfile").read_text(encoding="utf-8")
    for text in (lambda_build, dockerfile):
        assert "export --locked" in text or "export --project" in text
        assert "--locked" in text
        assert "--require-hashes" in text
        assert "--no-deps" in text
    assert re.search(r"ghcr\.io/astral-sh/uv:[\d.]+@sha256:[0-9a-f]{64}", dockerfile)
