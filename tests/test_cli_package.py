"""The customers' package holds every module the CLI imports, and nothing of the server."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _script():
    spec = importlib.util.spec_from_file_location("build_cli_package", ROOT / "scripts" / "build_cli_package.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_package_is_complete_and_needs_only_what_it_declares():
    script = _script()
    outside = set()
    for name in script.MODULES:
        for node in ast.walk(ast.parse((script.SOURCE / f"{name}.py").read_text())):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "davdeploy":
                    assert {alias.name for alias in node.names} <= set(script.MODULES)
                elif node.module.startswith("davdeploy."):
                    assert node.module.split(".")[1] in script.MODULES
                else:
                    outside.add(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                outside.update(alias.name.split(".")[0] for alias in node.names)
    import sys

    assert outside - set(sys.stdlib_module_names) == {"httpx", "keyring"}
