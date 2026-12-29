from davdeploy.repository_compatibility import assess_repository_compatibility


def test_root_container_layout_is_supported_without_reading_application_source() -> None:
    result = assess_repository_compatibility(
        {"manifests": ["Dockerfile", "requirements.txt"], "has_package_build_script": False}
    )

    assert result["status"] == "SUPPORTED_LAYOUT_FOUND"
    assert result["supported_paths"] == ["container"]


def test_lambda_and_static_entrypoints_are_reported_as_distinct_supported_paths() -> None:
    result = assess_repository_compatibility(
        {
            "manifests": ["index.py", "index.html", "package.json"],
            "has_package_build_script": True,
        }
    )

    assert result["status"] == "SUPPORTED_LAYOUT_FOUND"
    assert result["supported_paths"] == ["python-lambda", "static-site"]
    assert all("handler" not in item.lower() for item in result["evidence"])


def test_unsupported_or_nested_only_layout_is_blocked_with_remediation() -> None:
    result = assess_repository_compatibility(
        {"manifests": ["go.mod", "k8s", "terraform"]}
    )

    assert result["status"] == "UNSUPPORTED_LAYOUT"
    assert result["supported_paths"] == []
    assert any("Nested monorepo" in item for item in result["limitations"])


def test_malformed_manifest_collection_is_reported_as_unsupported() -> None:
    result = assess_repository_compatibility({"manifests": "Dockerfile"})

    assert result["status"] == "UNSUPPORTED_LAYOUT"
