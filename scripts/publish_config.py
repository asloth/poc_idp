#!/usr/bin/env python3
"""Seed + activate a rule-set config directly in DynamoDB (convenience for the first run).

Equivalent to a business-manager doing Save draft -> Publish in the Authoring screen, but
without a logged-in user. Writes the config at (process_type, version) and points ACTIVE at
it. Uses the AWS CLI (no boto3 dependency — the engine env is stdlib-only).

Usage: python scripts/publish_config.py [path-to-config.json]
       defaults to app/sample_data/process_hipotecario.json
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TF = os.path.join(HERE, "..", "infra", "terraform")
DEFAULT_CFG = os.path.join(HERE, "..", "app", "sample_data", "process_hipotecario.json")
REGION = os.environ.get("AWS_REGION", "us-east-1")


def table_prefix() -> str:
    try:
        out = subprocess.check_output(
            ["terraform", f"-chdir={TF}", "output", "-json", "dynamodb_tables"], text=True)
        any_name = next(iter(json.loads(out).values()))  # e.g. poc-idp-dev-runs
        return any_name.rsplit("-", 1)[0]
    except Exception:
        return os.environ.get("TABLE_PREFIX", "poc-idp-dev")


def put_item(table: str, item: dict) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump(item, fh)
        path = fh.name
    try:
        subprocess.run(
            ["aws", "dynamodb", "put-item", "--region", REGION,
             "--table-name", table, "--item", f"file://{path}"],
            check=True)
    finally:
        os.unlink(path)


def main() -> None:
    cfg_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_CFG
    with open(cfg_path, encoding="utf-8") as fh:
        config = json.load(fh)

    table = f"{table_prefix()}-process_config"
    pt, ver = config["process_type"], config["version"]

    put_item(table, {
        "process_type": {"S": pt}, "version": {"S": ver},
        "config": {"S": json.dumps(config, ensure_ascii=False)},
    })
    put_item(table, {
        "process_type": {"S": pt}, "version": {"S": "ACTIVE"},
        "active_version": {"S": ver},
    })
    print(f"Published {pt} {ver} (ACTIVE) to {table}")


if __name__ == "__main__":
    main()
