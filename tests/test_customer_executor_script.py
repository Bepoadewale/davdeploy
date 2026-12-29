from pathlib import Path


def test_image_build_evidence_uses_connection_scoped_ecr_read():
    script = Path("scripts/customer-workload-app-runner-pilot.sh").read_text()

    assert "aws ecr batch-get-image" in script
    assert "aws ecr describe-images" not in script


def test_private_source_auth_remains_available_through_filtered_checkout():
    script = Path("scripts/customer-workload-app-runner-pilot.sh").read_text()

    clone = script.index('git -c http.extraheader="$git_auth" clone')
    checkout = script.index(
        'git -c http.extraheader="$git_auth" -C "$source_dir" checkout --detach "$source_commit"'
    )
    clear_credentials = script.index("unset git_auth DAVDEPLOY_GITHUB_INSTALLATION_TOKEN")

    assert clone < checkout < clear_credentials
