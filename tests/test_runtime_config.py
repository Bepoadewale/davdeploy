"""Settings beyond Lambda's 4 KB environment load from one SSM parameter, fail closed."""

import json
import os

import pytest
from davdeploy.runtime_config import PARAMETER_ENV, RuntimeConfigError, load_runtime_config


class FakeSsm:
    def __init__(self, value):
        self.value = value
        self.names = []

    def get_parameter(self, *, Name):
        self.names.append(Name)
        if isinstance(self.value, Exception):
            raise self.value
        return {"Parameter": {"Value": self.value}}


def test_without_a_parameter_nothing_is_read(monkeypatch):
    monkeypatch.delenv(PARAMETER_ENV, raising=False)
    assert load_runtime_config(FakeSsm("{}")) == 0


def test_missing_settings_are_filled_and_real_environment_wins(monkeypatch):
    monkeypatch.setenv(PARAMETER_ENV, "/davdeploy/runtime-config")
    monkeypatch.setenv("DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED", "false")
    monkeypatch.delenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL", raising=False)
    ssm = FakeSsm(
        json.dumps(
            {
                "DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED": "true",
                "DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL": "https://example.invalid/t.yaml",
            }
        )
    )
    assert load_runtime_config(ssm) == 1
    assert ssm.names == ["/davdeploy/runtime-config"]
    assert os.environ["DAVDEPLOY_NOVA_APPLY_ROLE_SETUP_ENABLED"] == "false"
    assert os.environ["DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL"] == "https://example.invalid/t.yaml"
    monkeypatch.delenv("DAVDEPLOY_NOVA_APPLY_ROLE_TEMPLATE_URL")


@pytest.mark.parametrize(
    "value",
    [
        RuntimeError("throttled"),
        "not json",
        json.dumps(["DAVDEPLOY_X"]),
        json.dumps({"PATH": "/tmp"}),
        json.dumps({"DAVDEPLOY_X": 1}),
        json.dumps({PARAMETER_ENV: "/other"}),
    ],
)
def test_unreadable_or_malformed_config_stops_the_cold_start(monkeypatch, value):
    monkeypatch.setenv(PARAMETER_ENV, "/davdeploy/runtime-config")
    with pytest.raises(RuntimeConfigError):
        load_runtime_config(FakeSsm(value))


def test_a_parameter_that_differs_from_the_deployed_fingerprint_stops_the_cold_start(monkeypatch):
    import hashlib

    import pytest
    from davdeploy.runtime_config import RuntimeConfigError, load_runtime_config

    value = '{"DAVDEPLOY_FINGERPRINT_PROBE":"one"}'

    class Client:
        def get_parameter(self, Name):
            return {"Parameter": {"Value": value}}

    monkeypatch.setenv("DAVDEPLOY_RUNTIME_CONFIG_PARAMETER", "/davdeploy/runtime-config")
    monkeypatch.delenv("DAVDEPLOY_FINGERPRINT_PROBE", raising=False)
    monkeypatch.setenv(
        "DAVDEPLOY_RUNTIME_CONFIG_SHA256", hashlib.sha256(b"something else").hexdigest()
    )
    with pytest.raises(RuntimeConfigError, match="does not match"):
        load_runtime_config(Client())

    monkeypatch.setenv(
        "DAVDEPLOY_RUNTIME_CONFIG_SHA256", hashlib.sha256(value.encode()).hexdigest()
    )
    assert load_runtime_config(Client()) == 1
    import os

    assert os.environ["DAVDEPLOY_FINGERPRINT_PROBE"] == "one"
    monkeypatch.delenv("DAVDEPLOY_FINGERPRINT_PROBE")
