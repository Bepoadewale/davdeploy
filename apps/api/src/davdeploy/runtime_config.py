"""Static control-plane settings that do not fit Lambda's 4 KB environment.

Terraform writes them, as one JSON object of strings, to the SSM parameter named
by ``DAVDEPLOY_RUNTIME_CONFIG_PARAMETER``. Entry points call
:func:`load_runtime_config` before importing the application, so module-level
reads see the values. A real environment variable always wins. Any failure
raises, so a cold start never runs with half its configuration.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

PARAMETER_ENV = "DAVDEPLOY_RUNTIME_CONFIG_PARAMETER"
_SETTING_NAME = re.compile(r"DAVDEPLOY_[A-Z0-9_]{1,80}")


class RuntimeConfigError(RuntimeError):
    """The runtime config parameter is unreadable or malformed."""


def load_runtime_config(client: Any | None = None) -> int:
    """Fill missing settings from the runtime config parameter; return how many were set."""
    name = os.environ.get(PARAMETER_ENV, "")
    if not name:
        return 0
    if client is None:
        import boto3

        client = boto3.client("ssm")
    try:
        document = json.loads(client.get_parameter(Name=name)["Parameter"]["Value"])
    except Exception as error:  # any failure must stop the cold start
        raise RuntimeConfigError("runtime config parameter could not be read") from error
    if not isinstance(document, dict) or any(
        not isinstance(key, str)
        or not _SETTING_NAME.fullmatch(key)
        or key == PARAMETER_ENV
        or not isinstance(value, str)
        for key, value in document.items()
    ):
        raise RuntimeConfigError("runtime config parameter is malformed")
    loaded = 0
    for key, value in document.items():
        if key not in os.environ:
            os.environ[key] = value
            loaded += 1
    return loaded
