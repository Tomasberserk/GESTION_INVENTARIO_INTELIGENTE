"""Static contract checks for the synthetic S4-6 Locust workload."""

import re
from pathlib import Path

LOCUSTFILE = Path(__file__).resolve().parents[1] / "stress" / "locustfile.py"


def test_locust_requests_use_only_the_canonical_api_v1_prefix() -> None:
    source = LOCUSTFILE.read_text(encoding="utf-8")

    assert 'API_PREFIX = "/api/v1"' in source
    request_paths = re.findall(
        r"self\.client\.(?:get|post)\(\s*(?:f)?[\"']([^\"']+)[\"']",
        source,
    )
    assert request_paths
    assert all(path.startswith("{API_PREFIX}") for path in request_paths)


def test_locust_workload_uses_authenticated_catalog_route_without_empresa_id() -> None:
    source = LOCUSTFILE.read_text(encoding="utf-8")

    assert 'self.client.get(f"{API_PREFIX}/productos", name=f"{API_PREFIX}/productos")' in source
    assert "/productos/{self.empresa_id}" not in source


def test_locust_groups_dynamic_company_routes_for_a_meaningful_checkout_percentile() -> None:
    source = LOCUSTFILE.read_text(encoding="utf-8")

    assert 'name=f"{API_PREFIX}/dashboard/:empresa_id"' in source
    assert 'name=f"{API_PREFIX}/reportes/financieros/:empresa_id"' in source
    assert 'name=f"{API_PREFIX}/ventas/:empresa_id"' in source
