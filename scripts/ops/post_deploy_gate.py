#!/usr/bin/env python3
"""Check a control-plane deploy against /healthz/deep and roll the Lambdas back if it fails.

  snapshot   before apply: record each Lambda's code source (from Terraform state) and
             environment, and the runtime config parameter, into a private directory.
  check      after apply: poll the deep health endpoint until it passes or time runs out.
  rollback   restore the snapshot: the parameter first, then each function's code and
             environment, and wait for every update to finish.

On 1 January 2027 an apply updated the Lambdas and then failed on an IAM limit; the
new code could not read a secret and /healthz stayed green (#1015). The gate catches
that state and restores the last working code and settings. Infrastructure that
Terraform changed stays changed; the job still fails, so the next plan shows the drift.

Nothing this script prints holds a setting value: only function names, code digests
and check names.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

FUNCTIONS = {"aws_lambda_function.api": "api", "aws_lambda_function.worker": "worker"}
PARAMETER_ADDRESS = "aws_ssm_parameter.runtime_config"


# Cloudflare refuses the default Python-urllib agent with 403.
USER_AGENT = "davdeploy-post-deploy-gate"

def _state_resources(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    stack = [state.get("values", {}).get("root_module", {})]
    while stack:
        module = stack.pop()
        for resource in module.get("resources", []):
            found[resource["address"]] = resource.get("values", {})
        stack.extend(module.get("child_modules", []))
    return found


def snapshot(state_json: Path, out: Path, lambda_client: Any, ssm_client: Any) -> dict[str, Any]:
    resources = _state_resources(json.loads(state_json.read_text()))
    record: dict[str, Any] = {"functions": {}, "parameter": None}
    for address in FUNCTIONS:
        values = resources.get(address)
        if not values:
            raise SystemExit(f"Terraform state has no {address}; nothing to snapshot")
        name = values["function_name"]
        config = lambda_client.get_function_configuration(FunctionName=name)
        record["functions"][name] = {
            "s3_bucket": values["s3_bucket"],
            "s3_key": values["s3_key"],
            "s3_object_version": values.get("s3_object_version") or None,
            "code_sha256": config["CodeSha256"],
            "environment": (config.get("Environment") or {}).get("Variables") or {},
        }
    parameter = resources.get(PARAMETER_ADDRESS)
    if parameter:
        value = ssm_client.get_parameter(Name=parameter["name"])["Parameter"]["Value"]
        record["parameter"] = {"name": parameter["name"], "value": value}
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = out / "snapshot.json"
    path.write_text(json.dumps(record))
    os.chmod(path, 0o600)
    for name, function in record["functions"].items():
        print(f"snapshot: {name} code {function['code_sha256']}")
    return record


def check(
    url: str, deadline_seconds: float, interval: float = 10.0, opener=urllib.request.urlopen
) -> bool:
    deadline = time.monotonic() + deadline_seconds
    attempt = 0
    while True:
        attempt += 1
        status, checks = 0, {}
        try:
            with opener(
                urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": USER_AGENT}), timeout=30
            ) as response:
                status = response.status
                body = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            status = error.code
            try:
                body = json.loads(error.read().decode("utf-8"))
            except Exception:  # noqa: BLE001 - an unreadable body is a failed check
                body = {}
        except Exception:  # noqa: BLE001 - no response is a failed check
            body = {}
        checks = body.get("checks") if isinstance(body, dict) else {}
        failed = sorted(name for name, result in (checks or {}).items() if result != "ok")
        if status == 200 and isinstance(body, dict) and body.get("status") == "ok":
            print(f"deep health passed on attempt {attempt}: {sorted(checks or {})}")
            return True
        print(
            f"deep health attempt {attempt}: HTTP {status or 'no response'}; failed checks {failed}"
        )
        if time.monotonic() + interval > deadline:
            return False
        time.sleep(interval)


def rollback(snapshot_dir: Path, lambda_client: Any, ssm_client: Any) -> None:
    record = json.loads((snapshot_dir / "snapshot.json").read_text())
    parameter = record.get("parameter")
    if parameter:
        ssm_client.put_parameter(Name=parameter["name"], Value=parameter["value"], Overwrite=True)
        print(f"rollback: restored {parameter['name']}")
    waiter = lambda_client.get_waiter("function_updated_v2")
    for name, function in record["functions"].items():
        code: dict[str, Any] = {"S3Bucket": function["s3_bucket"], "S3Key": function["s3_key"]}
        if function["s3_object_version"]:
            code["S3ObjectVersion"] = function["s3_object_version"]
        lambda_client.update_function_code(FunctionName=name, **code)
        waiter.wait(FunctionName=name)
        lambda_client.update_function_configuration(
            FunctionName=name, Environment={"Variables": function["environment"]}
        )
        waiter.wait(FunctionName=name)
        restored = lambda_client.get_function_configuration(FunctionName=name)["CodeSha256"]
        if restored != function["code_sha256"]:
            raise SystemExit(
                f"rollback: {name} code is {restored}, expected {function['code_sha256']}"
            )
        print(f"rollback: {name} restored to code {restored}")


class AwsCli:
    """boto3-shaped calls through the runner's preinstalled AWS CLI.

    Arguments go through a private file, never the command line, so settings
    do not appear in the process list or the log.
    """

    def __init__(self, service: str) -> None:
        self.service = service

    def __getattr__(self, operation: str):
        def call(**arguments: Any) -> dict[str, Any]:
            import subprocess
            import tempfile

            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=True) as handle:
                os.chmod(handle.name, 0o600)
                json.dump(arguments, handle)
                handle.flush()
                result = subprocess.run(
                    [
                        "aws",
                        self.service,
                        operation.replace("_", "-"),
                        "--cli-input-json",
                        f"file://{handle.name}",
                        "--output",
                        "json",
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                )
            if result.returncode != 0:
                raise SystemExit(
                    f"aws {self.service} {operation.replace('_', '-')} failed (exit {result.returncode})"
                )
            return json.loads(result.stdout or "{}")

        return call

    def get_waiter(self, name: str):
        service = self.service

        class Waiter:
            def wait(self, FunctionName: str) -> None:
                import subprocess

                subprocess.run(
                    [
                        "aws",
                        service,
                        "wait",
                        name.replace("_", "-"),
                        "--function-name",
                        FunctionName,
                    ],
                    check=True,
                )

        return Waiter()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    snap = sub.add_parser("snapshot")
    snap.add_argument("--state-json", type=Path, required=True)
    snap.add_argument("--out", type=Path, required=True)
    chk = sub.add_parser("check")
    chk.add_argument("--url", required=True)
    chk.add_argument("--deadline-seconds", type=float, default=300)
    rb = sub.add_parser("rollback")
    rb.add_argument("--snapshot", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "check":
        return 0 if check(args.url, args.deadline_seconds) else 1
    lambda_client, ssm_client = AwsCli("lambda"), AwsCli("ssm")
    if args.command == "snapshot":
        snapshot(args.state_json, args.out, lambda_client, ssm_client)
    else:
        rollback(args.snapshot, lambda_client, ssm_client)
    return 0


if __name__ == "__main__":
    sys.exit(main())
