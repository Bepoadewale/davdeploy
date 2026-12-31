from pathlib import Path

SCRIPT = Path("scripts/control-plane-aurora-restore-drill.sh").read_text(encoding="utf-8")


def test_control_plane_restore_uses_the_deployed_aurora_serverless_shape():
    assert 'source_cluster="${DAVDEPLOY_CONTROL_PLANE_CLUSTER_ID:-davdeploy}"' in SCRIPT
    assert "restore-db-cluster-to-point-in-time" in SCRIPT
    assert "--use-latest-restorable-time" in SCRIPT
    assert "--db-instance-class db.serverless" in SCRIPT
    restore_call = SCRIPT.split("aws rds restore-db-cluster-to-point-in-time", 1)[1].split(">/dev/null", 1)[0]
    instance_call = SCRIPT.split("aws rds create-db-instance", 1)[1].split(">/dev/null", 1)[0]
    modify_call = SCRIPT.split("aws rds modify-db-cluster", 1)[1].split(">/dev/null", 1)[0]
    endpoint_call = SCRIPT.split("aws rds enable-http-endpoint", 1)[1].split(">/dev/null", 1)[0]
    assert "--no-publicly-accessible" not in restore_call
    assert "--no-publicly-accessible" in instance_call
    assert "--manage-master-user-password" in modify_call
    assert "--apply-immediately" in modify_call
    assert "--resource-arn \"$restored_arn\"" in endpoint_call
    assert "--no-deletion-protection" in SCRIPT
    assert "ServerlessV2ScalingConfiguration" in SCRIPT


def test_restore_checks_core_data_and_records_measured_recovery_fields():
    assert "rds-data execute-statement" in SCRIPT
    assert "DatabaseResumingException" in SCRIPT
    assert "attempt <= 18" in SCRIPT
    assert "sleep 10" in SCRIPT
    restore_start = SCRIPT.split('  restore-drill)\n', 1)[1]
    positions = [
        restore_start.index('source_fingerprint="$(fingerprint'),
        restore_start.index('source_cluster_json="$(cluster_json "$source_cluster")'),
        restore_start.index('latest_restorable_time="$(jq'),
        restore_start.index('drill_started="$(date -u +%s)"'),
        restore_start.index('aws rds create-db-instance'),
        restore_start.index('aws rds wait db-instance-available'),
        restore_start.index('aws rds modify-db-cluster'),
        restore_start.index('aws rds enable-http-endpoint'),
    ]
    assert positions == sorted(positions)
    assert 'restored_status" == "available"' in SCRIPT
    assert 'restored_http_endpoint" == "true"' in SCRIPT
    for table in (
        "schema_migrations",
        "organizations",
        "users",
        "projects",
        "infrastructure_plans",
        "generated_plan_runs",
        "audit_events",
        "support_tickets",
        "data_lifecycle_requests",
    ):
        assert table in SCRIPT
    assert "rto_seconds" in SCRIPT
    assert "rpo_seconds" in SCRIPT
    assert "integrity_match" in SCRIPT
    assert "LatestRestorableTime" in SCRIPT
    assert 'chmod 600 "$report_path"' in SCRIPT


def test_restore_target_and_cleanup_are_explicitly_guarded():
    assert 'restore_cluster="davdeploy-control-plane-restore-drill"' in SCRIPT
    assert 'restore_instance="davdeploy-control-plane-restore-drill-1"' in SCRIPT
    assert "RESTORE_DAVDEPLOY_CONTROL_PLANE_PITR" in SCRIPT
    assert '"${restore_cluster},${restore_instance}"' in SCRIPT
    assert "list-tags-for-resource" in SCRIPT
    assert "Evidence path already exists" in SCRIPT
    assert "--skip-final-snapshot" in SCRIPT
    assert "--delete-automated-backups" in SCRIPT


def test_aws_cli_args_are_nonempty_under_bash_nounset():
    assert "aws_args=(--no-cli-pager)" in SCRIPT
    assert 'if [[ -n "${AWS_PROFILE:-}" ]]; then aws_args+=(--profile "$AWS_PROFILE"); fi' in SCRIPT


def test_existing_restore_verification_is_read_only_and_withholds_fingerprints():
    verify_existing = SCRIPT.split('  verify-existing)\n', 1)[1].split('  restore-drill)\n', 1)[0]
    assert 'cluster_json "$restore_cluster"' in verify_existing
    assert 'describe-db-instances' in verify_existing
    assert 'fingerprint "$source_arn" "$source_secret_arn"' in verify_existing
    assert 'fingerprint "$restored_arn" "$restored_secret_arn"' in verify_existing
    assert '[[ "$source_fingerprint" == "$restored_fingerprint" ]]' in verify_existing
    assert 'no database values or credentials were returned' in verify_existing
    assert 'echo "$source_fingerprint"' not in verify_existing
    assert 'get-secret-value' not in verify_existing
