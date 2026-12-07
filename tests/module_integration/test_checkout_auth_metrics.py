"""HTTP regressions for authentication timing on the canonical checkout route."""

import math
import uuid

import pytest

from app.platform.metrics import checkout_metric_snapshot


def auth_count(client) -> float:
    response = client.get("/metrics")
    assert response.status_code == 200
    return checkout_metric_snapshot(response.text).auth_buckets[math.inf]


def pre_auth_count(client) -> float:
    snapshot = checkout_metric_snapshot(client.get("/metrics").text)
    return snapshot.pre_auth_buckets[math.inf]


def test_invalid_checkout_token_is_timed(client):
    """An attempted canonical checkout must time a rejected JWT as well."""
    before = auth_count(client)
    before_pre_auth = pre_auth_count(client)
    response = client.post(
        f"/api/v1/ventas/{uuid.uuid4()}",
        headers={"Authorization": "Bearer invalid-synthetic-token"},
        json={"detalles": [{"producto_id": str(uuid.uuid4()), "cantidad": 1}]},
    )
    assert response.status_code == 401
    assert auth_count(client) == before + 1
    assert pre_auth_count(client) == before_pre_auth + 1


@pytest.mark.parametrize("prefix,increment", [("/api/v1", 1), ("/api", 0), ("", 0)])
def test_real_checkout_times_only_canonical_auth(client, prefix, increment, monkeypatch):
    """Real sales count once; catalog reads and legacy aliases never add auth samples."""
    suffix = uuid.uuid4().hex
    monkeypatch.setenv("CHECKOUT_AUTH_DIAGNOSTICS", "true")
    registered = client.post(
        "/api/v1/auth/registro-completo",
        json={"nombre_comercial": "Tienda metricas", "nit_o_cedula": suffix,
              "email": f"metrics-{suffix}@example.com", "password": "Password123!",
              "rol": "admin"},
    )
    assert registered.status_code == 201
    payload = registered.json()
    company = payload["usuario"]["empresa_id"]
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    product = client.post(
        "/api/v1/productos", headers=headers,
        json={"nombre": "Producto metricas", "codigo_barras": suffix,
              "precio_costo": 1000, "precio_venta": 2000, "cantidad_actual": 2,
              "unidad_medida": "unidad"},
    )
    assert product.status_code == 201
    before = auth_count(client)
    before_pre_auth = pre_auth_count(client)
    before_db = checkout_metric_snapshot(client.get("/metrics").text).auth_db_buckets
    assert client.get(f"/api/v1/ventas/{company}", headers=headers).status_code == 200
    assert auth_count(client) == before
    assert pre_auth_count(client) == before_pre_auth
    sale = client.post(
        f"{prefix}/ventas/{company}", headers=headers,
        json={"detalles": [{"producto_id": product.json()["id"], "cantidad": 1}]},
    )
    assert sale.status_code == 201
    assert auth_count(client) == before + increment
    assert pre_auth_count(client) == before_pre_auth + increment
    metrics = client.get("/metrics").text
    after_db = checkout_metric_snapshot(metrics).auth_db_buckets
    for stage in ("connection_acquire", "user_lookup", "company_check", "sql_execute_total"):
        assert after_db.get(stage, {}).get(math.inf, 0) == before_db.get(stage, {}).get(math.inf, 0) + increment
    assert payload["access_token"] not in metrics
    assert company not in metrics
