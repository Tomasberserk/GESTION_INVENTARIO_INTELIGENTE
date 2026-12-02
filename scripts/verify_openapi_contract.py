"""Compare the live FastAPI schema with the governed OpenAPI YAML contract.

The script only reads the documented YAML.  It writes the comparison report to
the requested output path and returns a non-zero status when a difference is
found, so it can also serve as a CI gate when the contract is fully aligned.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


HTTP_METHODS = frozenset(
    {"delete", "get", "head", "options", "patch", "post", "put", "trace"}
)


def _operations(path_item: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        method: operation
        for method, operation in path_item.items()
        if method.lower() in HTTP_METHODS and isinstance(operation, dict)
    }


def _documented_server_base(documented: dict[str, Any]) -> str:
    for server in documented.get("servers", []):
        url = server.get("url") if isinstance(server, dict) else None
        if isinstance(url, str) and url.startswith("/"):
            return url.rstrip("/")
    return ""


def _canonical_live_paths(live: dict[str, Any], server_base: str) -> dict[str, Any]:
    paths = live.get("paths", {})
    if not server_base:
        return paths
    prefix = f"{server_base}/"
    return {
        path.removeprefix(server_base): path_item
        for path, path_item in paths.items()
        if path.startswith(prefix)
    }


def _response_schema(operation: dict[str, Any], status: str) -> Any:
    response = operation.get("responses", {}).get(status, {})
    content = response.get("content", {}) if isinstance(response, dict) else {}
    json_content = content.get("application/json", {})
    return json_content.get("schema") if isinstance(json_content, dict) else None


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def compare_openapi_documents(
    live: dict[str, Any], documented: dict[str, Any]
) -> dict[str, Any]:
    """Return deterministic structural differences without mutating either input."""

    live_paths = _canonical_live_paths(live, _documented_server_base(documented))
    documented_paths = documented.get("paths", {})
    live_path_names = set(live_paths)
    documented_path_names = set(documented_paths)

    method_mismatch: dict[str, Any] = {}
    response_mismatch: dict[str, Any] = {}
    for path in sorted(live_path_names & documented_path_names):
        live_operations = _operations(live_paths[path])
        documented_operations = _operations(documented_paths[path])
        live_methods = set(live_operations)
        documented_methods = set(documented_operations)
        if live_methods != documented_methods:
            method_mismatch[path] = {
                "missing_in_live": sorted(documented_methods - live_methods),
                "missing_in_yaml": sorted(live_methods - documented_methods),
            }

        operation_differences: dict[str, Any] = {}
        for method in sorted(live_methods & documented_methods):
            live_responses = set(live_operations[method].get("responses", {}))
            documented_responses = set(
                documented_operations[method].get("responses", {})
            )
            schema_mismatch = [
                status
                for status in sorted(live_responses & documented_responses)
                if _canonical(_response_schema(live_operations[method], status))
                != _canonical(_response_schema(documented_operations[method], status))
            ]
            if live_responses != documented_responses or schema_mismatch:
                operation_differences[method] = {
                    "missing_in_live": sorted(documented_responses - live_responses),
                    "missing_in_yaml": sorted(live_responses - documented_responses),
                    "schema_mismatch": schema_mismatch,
                }
        if operation_differences:
            response_mismatch[path] = operation_differences

    return {
        "method_mismatch": method_mismatch,
        "missing_in_live": sorted(documented_path_names - live_path_names),
        "missing_in_yaml": sorted(live_path_names - documented_path_names),
        "response_mismatch": response_mismatch,
    }


def _has_differences(result: dict[str, Any]) -> bool:
    return any(bool(value) for value in result.values())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--contract",
        type=Path,
        default=Path("07-api/contracts/openapi/openapi-spec.yaml"),
        help="Read-only YAML contract to compare.",
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    with args.contract.open(encoding="utf-8") as source:
        documented = yaml.safe_load(source)

    # OpenAPI generation imports the application's database module even though
    # this audit performs no database access.  Keep a caller-supplied URL
    # untouched; otherwise use an in-memory SQLite URL like the test suite.
    os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
    os.environ.setdefault("SECRET_KEY", "openapi-contract-audit-not-for-production")
    from app.main import app

    result = compare_openapi_documents(app.openapi(), documented)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 1 if _has_differences(result) else 0


if __name__ == "__main__":
    raise SystemExit(main())
