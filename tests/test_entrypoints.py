"""Module paths named by deployment config are contracts: each must resolve to real code.

Lambda handlers, CodeBuild runner modules, container commands and console scripts are
referenced by string from Terraform, Docker, Compose and pyproject.toml. Renaming or moving
one of these modules breaks a deployment without failing any import, so this test reads
every such reference and checks the module and attribute exist.
"""

from __future__ import annotations

import ast
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "apps" / "api" / "src"
SOURCES = {
    "Terraform": sorted((ROOT / "infrastructure" / "terraform").rglob("*.tf")),
    "Docker": [ROOT / "apps" / "api" / "Dockerfile"],
    "Compose": [ROOT / "docker-compose.yml"],
}
LAMBDA_HANDLER = re.compile(r'handler\s*=\s*"(davdeploy(?:\.\w+)+)\.(\w+)"')
RUN_MODULE = re.compile(r'(?:-m|"-m",)\s*"?(davdeploy(?:\.\w+)+)')
APP_TARGET = re.compile(r'"(davdeploy(?:\.\w+)+):(\w+)"')


def references() -> list[tuple[str, str, str | None]]:
    found: list[tuple[str, str, str | None]] = []
    for source, paths in SOURCES.items():
        for path in paths:
            text = path.read_text(encoding="utf-8")
            label = f"{source} {path.relative_to(ROOT)}"
            found += [(label, module, attr) for module, attr in LAMBDA_HANDLER.findall(text)]
            found += [(label, module, None) for module in RUN_MODULE.findall(text)]
            found += [(label, module, attr) for module, attr in APP_TARGET.findall(text)]
    scripts = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["scripts"]
    for target in scripts.values():
        module, attr = target.split(":")
        found.append(("pyproject.toml scripts", module, attr))
    return found


def module_file(module: str) -> Path | None:
    base = PACKAGE.joinpath(*module.split("."))
    for candidate in (base.with_suffix(".py"), base / "__init__.py", base / "__main__.py"):
        if candidate.is_file():
            return candidate
    return None


def top_level_names(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((alias.asname or alias.name).split(".")[0] for alias in node.names)
    return names


def test_expected_deployment_entrypoints_are_discovered() -> None:
    modules = {module for _, module, _ in references()}
    assert {
        "davdeploy.lambda_api",
        "davdeploy.lambda_worker",
        "davdeploy.nova_plan_codebuild",
        "davdeploy.nova_apply_codebuild",
        "davdeploy.main",
        "davdeploy.worker",
        "davdeploy.cli",
    } <= modules


@pytest.mark.parametrize("label,module,attr", references())
def test_deployment_entrypoint_resolves(label: str, module: str, attr: str | None) -> None:
    path = module_file(module)
    assert path is not None, f"{label} names missing module {module}"
    if attr is not None:
        assert attr in top_level_names(path), f"{label} names missing {module}.{attr}"
    if attr is None and path.name != "__main__.py":
        source = path.read_text(encoding="utf-8")
        assert 'if __name__ == "__main__"' in source, f"{module} is run with -m but has no main guard"
