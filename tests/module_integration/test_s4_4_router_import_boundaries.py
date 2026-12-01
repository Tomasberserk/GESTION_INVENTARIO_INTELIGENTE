"""TDD boundary enforcement and deliberate violation demo tests for S4-4."""
import configparser
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
IMPORTLINTER_PATH = REPO_ROOT / ".importlinter"
CONTRACT_SECTION = "importlinter:contract:routers-must-use-public-module-apis"
EXPECTED_FORBIDDEN_MODULES = {
    "app.services",
    "app.auth_tenancy.internal",
    "app.inventario.internal",
    "app.pos_ventas.internal",
    "app.soporte_crm.internal",
    "app.agente_ia.internal",
    "app.reportes_analytics.internal",
}


def _parse_multiline(value: str) -> list[str]:
    return [line.strip() for line in value.splitlines() if line.strip()]


def _resolve_lint_imports_executable() -> str:
    scripts_dir = Path(sys.executable).resolve().parent
    for candidate_name in ("lint-imports.exe", "lint-imports"):
        candidate = scripts_dir / candidate_name
        if candidate.exists():
            return str(candidate)
    resolved = shutil.which("lint-imports")
    assert resolved, "lint-imports executable not found in current environment"
    return resolved


def _run_lint_imports() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [_resolve_lint_imports_executable()],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def test_importlinter_declares_dedicated_routers_forbidden_contract():
    """Verify .importlinter declares the dedicated app.routers forbidden contract."""
    parser = configparser.ConfigParser()
    parser.read(IMPORTLINTER_PATH, encoding="utf-8")

    assert parser.has_section(CONTRACT_SECTION), (
        f".importlinter must declare dedicated section [{CONTRACT_SECTION}]"
    )
    section = parser[CONTRACT_SECTION]
    assert section.get("name", "").strip(), "Contract must declare a descriptive name"
    assert section.get("type", "").strip() == "forbidden"
    assert section.get("allow_indirect_imports", "").strip().lower() == "true"
    assert _parse_multiline(section.get("source_modules", "")) == ["app.routers"]
    assert set(_parse_multiline(section.get("forbidden_modules", ""))) == (
        EXPECTED_FORBIDDEN_MODULES
    )


def test_deliberate_router_violation_fails_lint_imports_and_recovers_cleanly():
    """Temporarily inject forbidden router imports, verify lint-imports fails, then clean up."""
    parser = configparser.ConfigParser()
    parser.read(IMPORTLINTER_PATH, encoding="utf-8")
    assert parser.has_section(CONTRACT_SECTION), (
        f".importlinter missing [{CONTRACT_SECTION}] before deliberate violation demo"
    )
    contract_name = parser[CONTRACT_SECTION]["name"].strip()

    probe_path = REPO_ROOT / "app" / "routers" / "_s4_4_deliberate_violation_probe.py"
    probe_source = (
        '"""Temporary S4-4 deliberate violation probe; deleted in finally."""\n'
        "from app.agente_ia.internal import service as _forbidden_internal  # noqa: F401\n"
        "from app.services import venta_service as _forbidden_service  # noqa: F401\n"
    )

    try:
        probe_path.write_text(probe_source, encoding="utf-8")
        violation_run = _run_lint_imports()
        violation_output = f"{violation_run.stdout}\n{violation_run.stderr}"

        assert violation_run.returncode != 0, (
            "lint-imports unexpectedly succeeded despite deliberate router violations:\n"
            f"{violation_output}"
        )
        assert contract_name in violation_output, (
            f"lint-imports output did not identify contract {contract_name!r}:\n{violation_output}"
        )
        assert "BROKEN" in violation_output
        assert "_s4_4_deliberate_violation_probe" in violation_output
        assert "app.services" in violation_output
        assert "app.agente_ia.internal" in violation_output
    finally:
        if probe_path.exists():
            probe_path.unlink()
        pycache_dir = probe_path.parent / "__pycache__"
        if pycache_dir.exists():
            for pyc in pycache_dir.glob("_s4_4_deliberate_violation_probe*.pyc"):
                pyc.unlink(missing_ok=True)

    assert not probe_path.exists(), "Temporary deliberate violation file was not removed"

    clean_run = _run_lint_imports()
    clean_output = f"{clean_run.stdout}\n{clean_run.stderr}"
    assert clean_run.returncode == 0, f"lint-imports did not recover cleanly:\n{clean_output}"
    assert "Contracts: 8 kept, 0 broken." in clean_output
