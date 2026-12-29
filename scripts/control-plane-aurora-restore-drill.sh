#!/usr/bin/env bash
set -euo pipefail

operation="${1:-}"
source_cluster="${DAVDEPLOY_CONTROL_PLANE_CLUSTER_ID:-davdeploy}"
restore_cluster="davdeploy-control-plane-restore-drill"
restore_instance="davdeploy-control-plane-restore-drill-1"
snapshot_id="${DAVDEPLOY_CONTROL_PLANE_SNAPSHOT_ID:-}"
report_path="${DAVDEPLOY_CONTROL_PLANE_EVIDENCE_PATH:-/tmp/davdeploy-control-plane-restore-evidence.json}"

require() {
  local name="$1"
  [[ -n "${!name:-}" ]] || { echo "${name} is required" >&2; exit 2; }
}

require EXPECTED_AWS_ACCOUNT_ID
require AWS_REGION
[[ "${DAVDEPLOY_CONTROL_PLANE_SCOPE:-control-plane}" == "control-plane" ]] || {
  echo "Control-plane scope guard failed" >&2
  exit 3
}

aws_args=()
if [[ -n "${AWS_PROFILE:-}" ]]; then aws_args+=(--profile "$AWS_PROFILE"); fi
account="$(aws sts get-caller-identity "${aws_args[@]}" --query Account --output text)"
[[ "$account" == "$EXPECTED_AWS_ACCOUNT_ID" ]] || {
  echo "AWS account guard failed" >&2
  exit 3
}

cluster_json() {
  aws rds describe-db-clusters "${aws_args[@]}" --region "$AWS_REGION" \
    --db-cluster-identifier "$1" --output json
}

source_cluster_json="$(cluster_json "$source_cluster")"
source_instances_json="$(aws rds describe-db-instances "${aws_args[@]}" --region "$AWS_REGION" --output json)"
source_status="$(jq -r '.DBClusters[0].Status' <<<"$source_cluster_json")"
engine="$(jq -r '.DBClusters[0].Engine' <<<"$source_cluster_json")"
source_arn="$(jq -r '.DBClusters[0].DBClusterArn' <<<"$source_cluster_json")"
subnet_group="$(jq -r '.DBClusters[0].DBSubnetGroup' <<<"$source_cluster_json")"
security_groups="$(jq -r '[.DBClusters[0].VpcSecurityGroups[].VpcSecurityGroupId] | join(" ")' <<<"$source_cluster_json")"
read -r -a security_group_ids <<<"$security_groups"
encrypted="$(jq -r '.DBClusters[0].StorageEncrypted' <<<"$source_cluster_json")"
http_endpoint="$(jq -r '.DBClusters[0].HttpEndpointEnabled' <<<"$source_cluster_json")"
source_secret_arn="$(jq -r '.DBClusters[0].MasterUserSecret.SecretArn // empty' <<<"$source_cluster_json")"
minimum_capacity="$(jq -r '.DBClusters[0].ServerlessV2ScalingConfiguration.MinCapacity' <<<"$source_cluster_json")"
maximum_capacity="$(jq -r '.DBClusters[0].ServerlessV2ScalingConfiguration.MaxCapacity' <<<"$source_cluster_json")"
pause_seconds="$(jq -r '.DBClusters[0].ServerlessV2ScalingConfiguration.SecondsUntilAutoPause // empty' <<<"$source_cluster_json")"

[[ "$source_status" == "available" && "$engine" == "aurora-postgresql" && "$encrypted" == "true" ]] || {
  echo "Source must be an available, encrypted Aurora PostgreSQL cluster" >&2
  exit 1
}
[[ "$http_endpoint" == "true" && -n "$source_secret_arn" ]] || {
  echo "Source Data API or managed database secret is unavailable" >&2
  exit 1
}
    [[ -n "$subnet_group" && ${#security_group_ids[@]} -gt 0 && "$minimum_capacity" != "null" && "$maximum_capacity" != "null" ]] || {
  echo "Source network or Serverless v2 configuration is incomplete" >&2
  exit 1
}
jq -e --arg cluster "$source_cluster" \
  '[.DBInstances[] | select(.DBClusterIdentifier == $cluster)] as $instances | ($instances | length > 0) and all($instances[]; .PubliclyAccessible == false)' \
  <<<"$source_instances_json" >/dev/null || {
  echo "Source cluster has no writer or a database instance is publicly accessible" >&2
  exit 1
}

fingerprint() {
  local resource_arn="$1" secret_arn="$2"
  aws rds-data execute-statement "${aws_args[@]}" --region "$AWS_REGION" \
    --resource-arn "$resource_arn" --secret-arn "$secret_arn" --database davdeploy \
    --sql "SELECT concat_ws('|', 'schema=' || COALESCE((SELECT max(version)::text FROM schema_migrations), '0'), 'orgs=' || (SELECT count(*) FROM organizations)::text || ':' || md5(COALESCE((SELECT string_agg(id, ',' ORDER BY id) FROM organizations), '')), 'users=' || (SELECT count(*) FROM users)::text || ':' || md5(COALESCE((SELECT string_agg(id, ',' ORDER BY id) FROM users), '')), 'projects=' || (SELECT count(*) FROM projects)::text || ':' || md5(COALESCE((SELECT string_agg(id, ',' ORDER BY id) FROM projects), '')), 'plans=' || (SELECT count(*) FROM infrastructure_plans)::text || ':' || md5(COALESCE((SELECT string_agg(id, ',' ORDER BY id) FROM infrastructure_plans), '')), 'runs=' || (SELECT count(*) FROM generated_plan_runs)::text || ':' || md5(COALESCE((SELECT string_agg(id, ',' ORDER BY id) FROM generated_plan_runs), '')), 'audits=' || (SELECT count(*) FROM audit_events)::text || ':' || md5(COALESCE((SELECT string_agg(id, ',' ORDER BY id) FROM audit_events), '')), 'support=' || (SELECT count(*) FROM support_tickets)::text || ':' || md5(COALESCE((SELECT string_agg(id, ',' ORDER BY id) FROM support_tickets), '')), 'requests=' || (SELECT count(*) FROM data_lifecycle_requests)::text || ':' || md5(COALESCE((SELECT string_agg(id, ',' ORDER BY id) FROM data_lifecycle_requests), '')))" \
    --query 'records[0][0].stringValue' --output text
}

case "$operation" in
  preflight)
    echo "Aurora restore preflight passed: source available, encrypted, private, Serverless v2 and Data API enabled"
    ;;
  restore-drill)
    require DAVDEPLOY_CONTROL_PLANE_SNAPSHOT_ID
    [[ "$snapshot_id" == rds:${source_cluster}-* || "$snapshot_id" == "${source_cluster}-manual-"* ]] || {
      echo "Snapshot must belong to the named control-plane cluster" >&2
      exit 2
    }
    [[ "${CONFIRM_CONTROL_PLANE_RESTORE:-}" == "RESTORE_DAVDEPLOY_CONTROL_PLANE_SNAPSHOT" ]] || {
      echo "Set CONFIRM_CONTROL_PLANE_RESTORE=RESTORE_DAVDEPLOY_CONTROL_PLANE_SNAPSHOT after reviewing the cost-bearing target" >&2
      exit 2
    }
    existing_cluster="$(aws rds describe-db-clusters "${aws_args[@]}" --region "$AWS_REGION" \
      --query "length(DBClusters[?DBClusterIdentifier=='${restore_cluster}'])" --output text)"
    existing_instance="$(aws rds describe-db-instances "${aws_args[@]}" --region "$AWS_REGION" \
      --query "length(DBInstances[?DBInstanceIdentifier=='${restore_instance}'])" --output text)"
    [[ "$existing_cluster" == "0" && "$existing_instance" == "0" ]] || {
      echo "Fixed restore target already exists; inspect it before proceeding" >&2
      exit 3
    }
    snapshot="$(aws rds describe-db-cluster-snapshots "${aws_args[@]}" --region "$AWS_REGION" \
      --db-cluster-snapshot-identifier "$snapshot_id" --output json)"
    [[ "$(jq -r '.DBClusterSnapshots[0].Status' <<<"$snapshot")" == "available" && \
       "$(jq -r '.DBClusterSnapshots[0].DBClusterIdentifier' <<<"$snapshot")" == "$source_cluster" && \
       "$(jq -r '.DBClusterSnapshots[0].StorageEncrypted' <<<"$snapshot")" == "true" ]] || {
      echo "Snapshot is unavailable, unencrypted, or belongs to another cluster" >&2
      exit 1
    }
    snapshot_time="$(jq -r '.DBClusterSnapshots[0].SnapshotCreateTime' <<<"$snapshot")"
    snapshot_epoch="$(python3 -c 'from datetime import datetime; import sys; print(int(datetime.fromisoformat(sys.argv[1].replace("Z", "+00:00")).timestamp()))' "$snapshot_time")"
    drill_started="$(date -u +%s)"
    rpo_seconds=$((drill_started - snapshot_epoch))
    [[ "$rpo_seconds" -ge 0 ]] || { echo "Snapshot creation time is later than drill start" >&2; exit 1; }
    source_fingerprint="$(fingerprint "$source_arn" "$source_secret_arn")"
    scaling="MinCapacity=${minimum_capacity},MaxCapacity=${maximum_capacity}"
    [[ -z "$pause_seconds" || "$pause_seconds" == "null" ]] || scaling+=",SecondsUntilAutoPause=${pause_seconds}"
    aws rds restore-db-cluster-from-snapshot "${aws_args[@]}" --region "$AWS_REGION" \
      --db-cluster-identifier "$restore_cluster" --snapshot-identifier "$snapshot_id" \
      --engine "$engine" --db-subnet-group-name "$subnet_group" \
      --vpc-security-group-ids "${security_group_ids[@]}" --no-publicly-accessible \
      --serverless-v2-scaling-configuration "$scaling" \
      --tags Key=Project,Value=davdeploy Key=Scope,Value=control-plane Key=Purpose,Value=restore-drill >/dev/null
    aws rds wait db-cluster-available "${aws_args[@]}" --region "$AWS_REGION" \
      --db-cluster-identifier "$restore_cluster"
    aws rds modify-db-cluster "${aws_args[@]}" --region "$AWS_REGION" \
      --db-cluster-identifier "$restore_cluster" --enable-http-endpoint >/dev/null
    aws rds wait db-cluster-available "${aws_args[@]}" --region "$AWS_REGION" \
      --db-cluster-identifier "$restore_cluster"
    aws rds create-db-instance "${aws_args[@]}" --region "$AWS_REGION" \
      --db-instance-identifier "$restore_instance" --db-cluster-identifier "$restore_cluster" \
      --engine "$engine" --db-instance-class db.serverless \
      --tags Key=Project,Value=davdeploy Key=Scope,Value=control-plane Key=Purpose,Value=restore-drill >/dev/null
    aws rds wait db-instance-available "${aws_args[@]}" --region "$AWS_REGION" \
      --db-instance-identifier "$restore_instance"
    restored_json="$(cluster_json "$restore_cluster")"
    restored_arn="$(jq -r '.DBClusters[0].DBClusterArn' <<<"$restored_json")"
    restored_secret_arn="$(jq -r '.DBClusters[0].MasterUserSecret.SecretArn // empty' <<<"$restored_json")"
    [[ -n "$restored_secret_arn" && "$(jq -r '.DBClusters[0].HttpEndpointEnabled' <<<"$restored_json")" == "true" ]] || {
      echo "Restored cluster is not ready for read-only integrity checks; preserve it for investigation" >&2
      exit 1
    }
    restored_fingerprint="$(fingerprint "$restored_arn" "$restored_secret_arn")"
    validation_finished="$(date -u +%s)"
    rto_seconds=$((validation_finished - drill_started))
    integrity="false"
    [[ "$source_fingerprint" == "$restored_fingerprint" ]] && integrity="true"
    mkdir -p "$(dirname "$report_path")"
    umask 077
    jq -n --arg source_cluster "$source_cluster" --arg restore_cluster "$restore_cluster" \
      --arg restore_instance "$restore_instance" --arg snapshot_id "$snapshot_id" \
      --arg snapshot_time "$snapshot_time" --arg snapshot_rpo_basis "snapshot age at restore start" \
      --arg source_fingerprint "$source_fingerprint" --arg restored_fingerprint "$restored_fingerprint" \
      --argjson rto_seconds "$rto_seconds" --argjson rpo_seconds "$rpo_seconds" \
      --argjson integrity_match "$integrity" \
      '{source_cluster:$source_cluster,restore_cluster:$restore_cluster,restore_instance:$restore_instance,snapshot_id:$snapshot_id,snapshot_time:$snapshot_time,rto_seconds:$rto_seconds,rpo_seconds:$rpo_seconds,rpo_basis:$snapshot_rpo_basis,integrity_match:$integrity_match,source_fingerprint:$source_fingerprint,restored_fingerprint:$restored_fingerprint}' >"$report_path"
    chmod 600 "$report_path"
    [[ "$integrity" == "true" ]] || { echo "Restore completed, but integrity fingerprints differ; preserve target and investigate" >&2; exit 1; }
    echo "Aurora restore verified: RTO=${rto_seconds}s, snapshot-age RPO=${rpo_seconds}s, integrity=match. Restore target remains for separately approved cleanup. Evidence: ${report_path}"
    ;;
  cleanup)
    [[ "${CONFIRM_CONTROL_PLANE_RESTORE_DELETE:-}" == "${restore_cluster},${restore_instance}" ]] || {
      echo "Set CONFIRM_CONTROL_PLANE_RESTORE_DELETE=${restore_cluster},${restore_instance} after verifying this exact cleanup target" >&2
      exit 2
    }
    if aws rds describe-db-instances "${aws_args[@]}" --region "$AWS_REGION" \
      --db-instance-identifier "$restore_instance" >/dev/null 2>&1; then
      aws rds delete-db-instance "${aws_args[@]}" --region "$AWS_REGION" \
        --db-instance-identifier "$restore_instance" --skip-final-snapshot --delete-automated-backups >/dev/null
      aws rds wait db-instance-deleted "${aws_args[@]}" --region "$AWS_REGION" \
        --db-instance-identifier "$restore_instance"
    fi
    if aws rds describe-db-clusters "${aws_args[@]}" --region "$AWS_REGION" \
      --db-cluster-identifier "$restore_cluster" >/dev/null 2>&1; then
      aws rds delete-db-cluster "${aws_args[@]}" --region "$AWS_REGION" \
        --db-cluster-identifier "$restore_cluster" --skip-final-snapshot >/dev/null
      aws rds wait db-cluster-deleted "${aws_args[@]}" --region "$AWS_REGION" \
        --db-cluster-identifier "$restore_cluster"
    fi
    echo "Exact Aurora restore target removed and verified absent"
    ;;
  *)
    echo "usage: $0 {preflight|restore-drill|cleanup}" >&2
    exit 2
    ;;
esac
