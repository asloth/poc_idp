#!/usr/bin/env bash
# Vendor the shared `idp` package into every Lambda source dir so Terraform's archive_file
# zips working code. Run this before `terraform plan/apply`.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP_IDP="$HERE/../../app/idp"

if [[ ! -d "$APP_IDP" ]]; then
  echo "ERROR: $APP_IDP not found" >&2
  exit 1
fi

for fn in ingestion extraction derivation validation read_api authoring; do
  dst="$HERE/lambda_src/$fn/idp"
  rm -rf "$dst"
  cp -r "$APP_IDP" "$dst"
  # drop bytecode caches
  find "$dst" -name '__pycache__' -type d -prune -exec rm -rf {} + 2>/dev/null || true
done

echo "Vendored idp/ into all lambda_src functions. Now run: terraform plan"
