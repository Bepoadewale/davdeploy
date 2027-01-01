#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
output_dir="${1:-${repo_root}/dist/lambda}"
case "${output_dir}" in
  /*) ;;
  *) output_dir="${repo_root}/${output_dir}" ;;
esac
build_root="$(mktemp -d "${TMPDIR:-/tmp}/davdeploy-lambda.XXXXXX")"

cleanup() {
  case "${build_root}" in
    "${TMPDIR:-/tmp}"/davdeploy-lambda.*) rm -rf -- "${build_root}" ;;
    *) printf 'Refusing to clean unexpected path: %s\n' "${build_root}" >&2 ;;
  esac
}
trap cleanup EXIT

command -v uv >/dev/null || { printf 'uv is required to build from uv.lock\n' >&2; exit 1; }
mkdir -p "${output_dir}" "${build_root}/package"
# Runtime dependencies come only from uv.lock, with hashes, so the package matches CI and Docker.
uv export --project "${repo_root}" --locked --no-emit-project --format requirements-txt \
  --output-file "${build_root}/requirements.txt" >/dev/null
python3.12 -m pip install --quiet --disable-pip-version-check --require-hashes \
  --target "${build_root}/package" --requirement "${build_root}/requirements.txt"
rm -rf -- "${build_root}/package/bin"
python3.12 -m pip install --quiet --disable-pip-version-check --no-deps \
  --target "${build_root}/package" "${repo_root}"
# Lambda handlers never use console scripts; the two installs above would otherwise collide on bin/.
rm -rf -- "${build_root}/package/bin"
find "${build_root}/package" -type d -name '__pycache__' -prune -exec rm -rf -- {} +
# /var/task is read-only, so without compiled files every cold start compiles each module again.
# unchecked-hash: the files are immutable, and zip timestamps would make Python reject them.
python3.12 -m compileall -q -j 0 --invalidation-mode unchecked-hash \
  -s "${build_root}/package" -p /var/task "${build_root}/package"
(
  cd "${build_root}/package"
  zip -qr "${output_dir}/davdeploy-control-plane.zip" .
)
printf 'Built %s\n' "${output_dir}/davdeploy-control-plane.zip"
