"""Safety contract for the local-only S4-6 Locust runner."""

import json
import runpy
import tempfile
from pathlib import Path

import pytest

from scripts.run_s4_6_locust import (
    checkout_fixture_path,
    checkout_phase_p95_bounds,
    cleanup_fixture_file,
    create_checkout_fixtures,
    evaluate_nfr01_status,
    validate_local_http_target,
    validate_test_database_url,
)

RUNNER = Path(__file__).resolve().parents[2] / "scripts" / "run_s4_6_locust.py"
CHECKOUT_SCENARIO = Path(__file__).resolve().parents[1] / "stress" / "locust_checkout_only.py"


def test_preflight_accepts_only_local_http_hosts() -> None:
    assert validate_local_http_target("http://127.0.0.1:8099") == "http://127.0.0.1:8099"
    assert validate_local_http_target("http://localhost:8099/") == "http://localhost:8099"

    with pytest.raises(ValueError, match="local"):
        validate_local_http_target("https://gestion-neiva.onrender.com")


def test_preflight_rejects_remote_or_non_test_postgresql_databases() -> None:
    assert (
        validate_test_database_url(
            "postgresql://load_user:load_pass@127.0.0.1:5432/gestion_neiva_s4_6"
        )
        == "postgresql://load_user:load_pass@127.0.0.1:5432/gestion_neiva_s4_6"
    )

    with pytest.raises(ValueError, match="local"):
        validate_test_database_url("postgresql://user:pass@db.example.com:5432/test")
    with pytest.raises(ValueError, match="test|s4_6|locust"):
        validate_test_database_url("postgresql://user:pass@localhost:5432/gestion_neiva")


def test_smoke_uses_an_email_domain_accepted_by_the_registration_schema() -> None:
    source = RUNNER.read_text(encoding="utf-8")

    assert "@example.com" in source
    assert "@example.test" not in source


def test_checkout_fixture_is_temporary_and_cleanup_removes_it() -> None:
    fixture_path = checkout_fixture_path()
    assert fixture_path.parent == Path(tempfile.gettempdir()).resolve()

    fixture_path.write_text("[]", encoding="utf-8")
    cleanup_fixture_file(fixture_path)
    assert not fixture_path.exists()


def test_checkout_fixtures_are_provisioned_before_locust_without_a_sale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each virtual user receives an independent tenant and stocked product first."""

    calls: list[tuple[str, str, dict[str, object] | None, str | None]] = []

    def fake_request(
        method: str,
        url: str,
        payload: dict[str, object] | None = None,
        token: str | None = None,
    ) -> tuple[int, dict[str, object]]:
        calls.append((method, url, payload, token))
        if url.endswith("/registro-completo"):
            ordinal = len([call for call in calls if call[1].endswith("/registro-completo")])
            return 201, {
                "access_token": f"token-{ordinal}",
                "usuario": {"empresa_id": f"empresa-{ordinal}"},
            }
        if url.endswith("/productos"):
            ordinal = len([call for call in calls if call[1].endswith("/productos")])
            return 201, {"id": f"producto-{ordinal}"}
        raise AssertionError(f"Ruta de fixture inesperada: {url}")

    monkeypatch.setattr("scripts.run_s4_6_locust._request_json", fake_request)
    fixture_path = tmp_path / "checkout-fixtures.json"

    create_checkout_fixtures("http://127.0.0.1:8099", 2, fixture_path)

    assert json.loads(fixture_path.read_text(encoding="utf-8")) == [
        {"token": "token-1", "empresa_id": "empresa-1", "producto_id": "producto-1"},
        {"token": "token-2", "empresa_id": "empresa-2", "producto_id": "producto-2"},
    ]
    assert len(calls) == 4
    assert all("/ventas/" not in url for _, url, _, _ in calls)
    product_payloads = [payload for _, url, payload, _ in calls if url.endswith("/productos")]
    assert all(payload and payload["cantidad_actual"] == 10_000 for payload in product_payloads)


def test_checkout_only_scenario_contains_no_non_checkout_business_requests() -> None:
    source = CHECKOUT_SCENARIO.read_text(encoding="utf-8")

    assert 'name=f"{API_PREFIX}/ventas/:empresa_id"' in source
    for forbidden in ("registro-completo", "/productos", "/dashboard", "/reportes"):
        assert forbidden not in source


def test_invalid_fixture_fails_before_locust_can_apply_global_monkeypatches() -> None:
    """Fixture preflight must not mutate the test process through Locust imports."""

    source = CHECKOUT_SCENARIO.read_text(encoding="utf-8")
    assert source.index("_fixtures = load_checkout_fixtures()") < source.index("from locust import")


def test_checkout_only_scenario_rejects_missing_or_malformed_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("S4_6_LOCUST_FIXTURE", raising=False)
    with pytest.raises(RuntimeError, match="no está definido"):
        runpy.run_path(str(CHECKOUT_SCENARIO))

    malformed = tmp_path / "malformed.json"
    malformed.write_text('{"not": "a list"}', encoding="utf-8")
    monkeypatch.setenv("S4_6_LOCUST_FIXTURE", str(malformed))
    with pytest.raises(RuntimeError, match="lista"):
        runpy.run_path(str(CHECKOUT_SCENARIO))


def test_checkout_phase_summary_uses_only_known_phases_and_p95_bucket() -> None:
    metrics = "\n".join(
        [
            'checkout_phase_duration_seconds_bucket{phase="tenancy",le="0.01"} 40',
            'checkout_phase_duration_seconds_bucket{phase="tenancy",le="0.05"} 49',
            'checkout_phase_duration_seconds_bucket{phase="tenancy",le="0.1"} 50',
            'checkout_phase_duration_seconds_bucket{phase="commit",le="0.01"} 47',
            'checkout_phase_duration_seconds_bucket{phase="commit",le="0.05"} 50',
            'checkout_phase_duration_seconds_bucket{phase="unknown",le="0.01"} 99',
        ]
    )

    assert checkout_phase_p95_bounds(metrics) == {"commit": 0.05, "tenancy": 0.05}


def test_nfr01_does_not_pass_when_phase_metrics_are_missing() -> None:
    all_phases = {
        "tenancy": 0.01,
        "sale_initialize": 0.01,
        "stock_lock": 0.01,
        "commit": 0.01,
    }

    assert evaluate_nfr01_status(299, all_phases) == "PASS"
    assert evaluate_nfr01_status(300, all_phases) == "FAIL"
    assert evaluate_nfr01_status(100, {"commit": 0.01}) == "FAIL"
