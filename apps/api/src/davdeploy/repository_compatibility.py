"""Check the root repository layouts supported by customer build paths."""

from __future__ import annotations

from typing import Any


def assess_repository_compatibility(analysis: dict[str, Any]) -> dict[str, Any]:
    """Return deterministic build-layout evidence without executing repository code."""
    raw_manifests = analysis.get("manifests", [])
    manifests = {
        item for item in raw_manifests if isinstance(item, str)
    } if isinstance(raw_manifests, (list, tuple)) else set()
    evidence: list[str] = []
    supported_paths: list[str] = []

    if "Dockerfile" in manifests:
        supported_paths.append("container")
        evidence.append("A root Dockerfile is present; the isolated container builder can validate it.")

    if "index.py" in manifests:
        supported_paths.append("python-lambda")
        evidence.append("A root index.py is present; the isolated Lambda packager checks index.handler.")

    if "index.html" in manifests:
        supported_paths.append("static-site")
        evidence.append("A root index.html is present for the static-site publisher.")

    if analysis.get("has_package_build_script") is True:
        if "static-site" not in supported_paths:
            supported_paths.append("static-site")
        evidence.append("package.json defines a build script for the isolated static-site builder.")

    if supported_paths:
        return {
            "status": "SUPPORTED_LAYOUT_FOUND",
            "supported_paths": supported_paths,
            "evidence": evidence,
            "limitations": [
                "Checks only bounded root-level manifests and build layout; it does not execute customer code.",
                "The selected builder performs a second validation before any customer cloud plan can apply.",
            ],
        }

    return {
        "status": "UNSUPPORTED_LAYOUT",
        "supported_paths": [],
        "evidence": [],
        "limitations": [
            "DavDeploy currently supports a root Dockerfile, root index.py, root index.html, or a root package.json with a build script.",
            "Nested monorepo applications and other runtimes must be moved to a supported root layout before planning.",
        ],
    }
