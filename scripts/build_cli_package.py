"""Build the customers' CLI: one small wheel, without the server's code or its dependencies.

    python scripts/build_cli_package.py OUTPUT_FOLDER
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

VERSION = "1.0.0"
SOURCE = Path(__file__).resolve().parents[1] / "apps" / "api" / "src" / "davdeploy"
MODULES = ("__init__", "cli", "cli_auth", "client", "lifecycle_client", "progress")

README = """# DavDeploy command line

Plan, approve and deploy with [DavDeploy](https://davdeploy.tech).

    davdeploy auth login
    davdeploy --help
"""
PROJECT = f"""[build-system]
requires = ["setuptools==80.9.0"]
build-backend = "setuptools.build_meta"

[project]
name = "davdeploy-cli"
version = "{VERSION}"
description = "The DavDeploy command line."
readme = "README.md"
requires-python = ">=3.12"
dependencies = ["httpx>=0.27,<1", "keyring>=25,<26"]

[project.urls]
Homepage = "https://davdeploy.tech"

[project.scripts]
davdeploy = "davdeploy.cli:main"

[tool.setuptools]
packages = ["davdeploy"]
"""


def build(output: Path) -> Path:
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        (root / "davdeploy").mkdir()
        for name in MODULES:
            shutil.copyfile(SOURCE / f"{name}.py", root / "davdeploy" / f"{name}.py")
        (root / "pyproject.toml").write_text(PROJECT)
        (root / "README.md").write_text(README)
        subprocess.run(["uv", "build", "--wheel", "--out-dir", str(output.resolve()), str(root)], check=True)
    return output / f"davdeploy_cli-{VERSION}-py3-none-any.whl"


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
