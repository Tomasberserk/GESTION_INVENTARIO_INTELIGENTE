"""Contract evidence for Sprint 4 closure (S4-6)."""

import os
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from scripts.verify_openapi_contract import compare_openapi_documents


def _operation(status: str, schema: dict) -> dict:
    return {
        "responses": {
            status: {
                "content": {
                    "application/json": {
                        "schema": schema,
                    },
                },
            },
        },
    }


def test_comparator_reports_paths_methods_responses_and_schemas() -> None:
    documented = {
        "paths": {
            "/productos": {
                "get": _operation("200", {"type": "array"}),
                "post": _operation("201", {"type": "object"}),
            },
            "/solo-documentado": {"get": _operation("200", {"type": "object"})},
        },
    }
    live = {
        "paths": {
            "/productos": {
                "get": _operation("200", {"type": "object"}),
                "delete": _operation("204", {}),
            },
            "/solo-vivo": {"get": _operation("200", {"type": "object"})},
        },
    }

    result = compare_openapi_documents(live, documented)

    assert result == {
        "method_mismatch": {
            "/productos": {
                "missing_in_live": ["post"],
                "missing_in_yaml": ["delete"],
            },
        },
        "missing_in_live": ["/solo-documentado"],
        "missing_in_yaml": ["/solo-vivo"],
        "response_mismatch": {
            "/productos": {
                "get": {
                    "missing_in_live": [],
                    "missing_in_yaml": [],
                    "schema_mismatch": ["200"],
                },
            },
        },
    }


def test_comparator_is_read_only_for_documented_contract() -> None:
    documented = {"paths": {"/salud": {"get": _operation("200", {"type": "object"})}}}
    original = deepcopy(documented)

    compare_openapi_documents({"paths": {}}, documented)

    assert documented == original


def test_comparator_normalizes_the_documented_server_base_path() -> None:
    documented = {
        "servers": [{"url": "/api/v1"}],
        "paths": {"/productos": {"get": _operation("200", {"type": "array"})}},
    }
    live = {
        "paths": {
            "/api/v1/productos": {"get": _operation("200", {"type": "array"})},
            "/productos": {"get": _operation("200", {"type": "array"})},
        },
    }

    assert compare_openapi_documents(live, documented) == {
        "method_mismatch": {},
        "missing_in_live": [],
        "missing_in_yaml": [],
        "response_mismatch": {},
    }


def test_cli_writes_evidence_when_executed_by_file_path(tmp_path: Path) -> None:
    project_root = Path(__file__).resolve().parents[2]
    output = tmp_path / "openapi-diff.json"
    environment = os.environ.copy()
    environment.pop("DATABASE_URL", None)
    environment.pop("SECRET_KEY", None)

    subprocess.run(
        [
            sys.executable,
            "scripts/verify_openapi_contract.py",
            "--output",
            str(output),
        ],
        cwd=project_root,
        check=False,
        capture_output=True,
        env=environment,
        text=True,
    )

    assert output.is_file()


def test_canonical_governance_documents_reference_current_s4_6_evidence() -> None:
    project_root = Path(__file__).resolve().parents[2]
    sdd_guide = (project_root / "00-sdd-guide.md").read_text(encoding="utf-8")
    api_readme = (project_root / "07-api" / "README.md").read_text(encoding="utf-8")
    traceability = (
        project_root / "04-requirements" / "traceability-matrix.md"
    ).read_text(encoding="utf-8")
    evidence_matrix = (
        project_root / "docs" / "audits" / "MATRIZ_EVIDENCIA_GOBERNANZA.md"
    ).read_text(encoding="utf-8")
    agent_protocol = (project_root / "AGENTS.md").read_text(encoding="utf-8")
    git_conventions = (
        project_root / "00-governance" / "git-conventions.md"
    ).read_text(encoding="utf-8")

    assert "001" in sdd_guide and "015" in sdd_guide
    assert "2026-12-02-openapi-diff.json" in api_readme
    assert "#46940115549" in traceability
    assert "83.99%" in traceability
    assert "#46940115549" in evidence_matrix
    assert "feature → dev → main" in agent_protocol
    assert "feature → dev → main" in git_conventions
