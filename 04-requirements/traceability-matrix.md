# 04 — Traceability Matrix

- **Last audit:** 2026-12-02 (S4-6 reconciliation — evidence package in progress)
- **NFR-01 / NFR-07 update:** 2026-12-07 (partial load evidence and published CI verification).
- **Evidence policy:** Status values follow `PASS`, `PARTIAL`, `FAIL`, or `NO VERIFICADO`. No item is marked `PASS` without an executable CI run, artifact, or direct repository verification.

> **Evidencia vigente de calidad:** [GitHub Actions Run #47922220750](https://github.com/Tomasberserk/GESTION_INVENTARIO_INTELIGENTE/actions/runs/47922220750) sobre
> `d9a17f5` ejecutó `223 passed, 0 failed, 0 skipped`, cobertura global
> `84.61%`, cobertura de `app/pos_ventas/*` `95%`, ocho contratos de
> `lint-imports` y empaquetado Docker exitoso. Las referencias previas a Runs
> de Sprints 1–2 se conservan como trazabilidad histórica; esta corrida es la
> fuente vigente para la revisión publicada. El rendimiento NFR-01 continúa abierto.

## User stories (`HU-01` .. `HU-12`)

**Tabla 1**
*Matriz de trazabilidad bidireccional entre Historias de Usuario (`HU-NN`), Reglas de Negocio (`BR-NN`), Módulos, Diseño, Casos de Prueba (`TC-NNN`) y Nodos Automatizados de Pytest*

| HU-NN | Linked BR | Module | Design document | Formal Test Case | Automated Pytest Node | Status | Evidence |
|---|---|---|---|---|---|---|---|
| HU-01 | `BR-03`, `BR-08` | `auth_tenancy` | [`models.md`](../06-data/models.md) | [`TC-001`](../11-quality/cases/TC-001.md) | `tests/test_auth.py::test_login_exitoso` | `PASS` | Run `#45914762624` (`98 passed, 0 skipped`) + `test_store_journey_e2e.py` |
| HU-02 | `BR-05`, `BR-10` | `inventario` | [`models.md`](../06-data/models.md) | [`TC-002`](../11-quality/cases/TC-002.md) | `tests/test_owasp_security.py::test_aislamiento_multitenant_codigo_barras_y_soft_delete` | `PASS` | Run `#45914762624` (note: partial unique index `WHERE is_active = true` planned in `015` per `ADR-006`) |
| HU-03 | `BR-11` | `inventario` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) | [`TC-003`](../11-quality/cases/TC-003.md) | `tests/test_agente_rbac_reabastecer.py::test_consulta_vencimientos_rapida` | `PASS` | Run `#45914762624` |
| HU-04 | `BR-06` | `pos_ventas` | [`module-boundaries.md`](../02-domain/module-boundaries.md) | [`TC-004`](../11-quality/cases/TC-004.md) | `tests/test_fase2_backend_rbac.py::test_catalogo_ciego_cajero_no_recibe_precios_de_costo` + `tests/end_to_end/test_store_journey_e2e.py::test_complete_store_e2e_journey_v1` | `PASS` | Run `#45914762624` (blind catalog + subtotal calculation verified in E2E) |
| HU-05 | `BR-01`, `BR-04` | `pos_ventas` | [`ADR-003`](../05-architecture/decisions/records/ADR-003-concurrencia-inventario-pos.md) | [`TC-005`](../11-quality/cases/TC-005.md) | `tests/test_concurrencia_real.py::test_concurrencia_dos_ventas_compitiendo_stock_uno` + `tests/integration/postgres/test_concurrencia_postgres.py` | `PASS` | Run `#45914762624` (PostgreSQL 16 live concurrency + HTTP `422` contract) |
| HU-06 | `BR-02` | `pos_ventas` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) · [`ADR-006`](../05-architecture/decisions/records/ADR-006-aislamiento-tenancy-uuid-fachadas.md) | [`TC-006`](../11-quality/cases/TC-006.md) | `tests/test_fase1_rbac_modelos.py::test_trazabilidad_historica_snapshot_permanente` | `PARTIAL` | `precio_unitario` y `vendedor_nombre_snapshot` verificados (`PASS`); `producto_nombre_snapshot` pendiente de migración `015` (`ADR-006`) |
| HU-07 | `BR-03` | `soporte_crm` | [`module-boundaries.md`](../02-domain/module-boundaries.md) | [`TC-007`](../11-quality/cases/TC-007.md) | `tests/test_soporte_crm.py::test_usuario_puede_crear_ticket` | `PASS` | Run `#45914762624` |
| HU-08 | `BR-08` | `soporte_crm` | [`rest-conventions.md`](../07-api/rest-conventions.md) | [`TC-008`](../11-quality/cases/TC-008.md) | `tests/test_soporte_crm.py::test_flujo_completo_ticket_respuesta` | `PASS` | Run `#45914762624` |
| HU-09 | `BR-09`, `BR-12` | `agente_ia` | [`module-boundaries.md`](../02-domain/module-boundaries.md) | [`TC-009`](../11-quality/cases/TC-009.md) | `tests/test_agente_rbac_reabastecer.py::test_admin_reabastece_con_nuevo_costo_y_alerta_margen` | `PASS` | Run `#45914762624` (live Whisper STT roundtrip not executed in CI) |
| HU-10 | `BR-09`, `BR-12` | `agente_ia` | [`overview.md`](../01-context/overview.md) | [`TC-010`](../11-quality/cases/TC-010.md) | `tests/test_agente_produccion.py::test_t05_doble_confirmacion_idempotente` | `PASS` | Run `#45914762624` |
| HU-11 | `BR-03`, `BR-06` | `reportes_analytics` | [`overview.md`](../01-context/overview.md) | [`TC-011`](../11-quality/cases/TC-011.md) | `tests/test_fase2_backend_rbac.py::test_actividad_del_dia_timezone_colombia` | `PASS` | Run `#45914762624` |
| HU-12 | `BR-03` | `reportes_analytics` | [`scope.md`](../01-context/scope.md) | [`TC-012`](../11-quality/cases/TC-012.md) | `tests/test_fase2_backend_rbac.py::test_blindaje_rbac_cajero_bloqueado_de_admin_endpoints` | `PARTIAL` | RBAC blocking verified (`PASS`); automated assertion of Excel `.xlsx` binary payload generation in `pytest`: `NO VERIFICADO` |

*Nota.* Los 12 nodos de `pytest` existen en el repositorio y fueron ejecutados en PostgreSQL 16 en GitHub Actions Run `#45914762624` (commit `91cdf2b`). Fuente: Elaboración propia (2026).

## Business rules (`BR-01` .. `BR-12`)

**Tabla 2**
*Trazabilidad explícita de Reglas de Negocio (`BR-01`..`BR-12`) hacia Módulo Propietario, Diseño, Caso de Prueba y Estado de Verificación*

| BR-NN | Rule Summary | Owning Module | Design Document | Linked HU / TC | Automated Verification | Status |
|---|---|---|---|---|---|---|
| BR-01 | Rechazar venta si `cantidad_actual < cantidad_solicitada` (HTTP `422`) | `pos_ventas` / `inventario` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) | `HU-05` / `TC-005` | `tests/module_integration/test_facades_integration.py::test_checkout_when_stock_insufficient_returns_422_and_preserves_stock` | `PASS` |
| BR-02 | Congelar `precio_unitario` y nombre de producto en `DetalleVenta` | `pos_ventas` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) · [`ADR-006`](../05-architecture/decisions/records/ADR-006-aislamiento-tenancy-uuid-fachadas.md) | `HU-06` / `TC-006` | `tests/test_fase1_rbac_modelos.py::test_trazabilidad_historica_snapshot_permanente` | `PARTIAL` *(falta `producto_nombre_snapshot` en migración `015`)* |
| BR-03 | Aislamiento estricto por `empresa_id` (Zero Leakage) | `auth_tenancy` (cross-cutting) | [`ADR-002`](../05-architecture/decisions/records/ADR-002-aislamiento-multitenant.md) · [`ADR-006`](../05-architecture/decisions/records/ADR-006-aislamiento-tenancy-uuid-fachadas.md) | `HU-01`, `HU-07`, `HU-11` | `tests/test_fase2_backend_rbac.py::test_aislamiento_multi_tenant_anti_idor` | `PARTIAL` *(API `PASS`; 4 FKs cruzadas `DAT-03` pendientes de `S3-2`/`S3-3`)* |
| BR-04 | Checkout ACID con `SELECT ... FOR UPDATE` ordenado | `pos_ventas` | [`ADR-003`](../05-architecture/decisions/records/ADR-003-concurrencia-inventario-pos.md) | `HU-05` / `TC-005` | `tests/integration/postgres/test_concurrencia_postgres.py` + `tests/unit/test_domain_unit.py` | `PASS` |
| BR-05 | Soft delete (`is_active = False`), sin borrado físico | `inventario`, `auth_tenancy` | [`database-conventions.md`](../06-data/database-conventions.md) · [`ADR-006`](../05-architecture/decisions/records/ADR-006-aislamiento-tenancy-uuid-fachadas.md) | `HU-02` / `TC-002` | `tests/test_owasp_security.py::test_aislamiento_multitenant_codigo_barras_y_soft_delete` | `PARTIAL` *(cascades `ON DELETE CASCADE` en `Empresa` pendientes de retiro en `S3-2`)* |
| BR-06 | Total de venta derivado de la suma de subtotales | `pos_ventas` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) | `HU-04`, `HU-11` | `tests/end_to_end/test_store_journey_e2e.py::test_complete_store_e2e_journey_v1` | `PASS` |
| BR-07 | Plan Basic máximo 3 cajeros activos (`MAX_CAJEROS_BASIC = 3`) | `auth_tenancy` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) | `HU-01` | `tests/test_fase2_backend_rbac.py` | `PASS` |
| BR-08 | Trial expirado sin plan pago bloquea escrituras (`403`) | `auth_tenancy` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) | `HU-01`, `HU-08` | `tests/test_entitlements_trial.py` | `PASS` |
| BR-09 | Endpoints `/agente/*` restringidos a planes Pro/Premium | `agente_ia` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) | `HU-09`, `HU-10` | `tests/test_entitlements_trial.py` | `PASS` |
| BR-10 | `codigo_barras` único por empresa (`uq_producto_empresa_barras`) | `inventario` | [`models.md`](../06-data/models.md) · [`ADR-006`](../05-architecture/decisions/records/ADR-006-aislamiento-tenancy-uuid-fachadas.md) | `HU-02` / `TC-002` | `tests/test_owasp_security.py::test_aislamiento_multitenant_codigo_barras_y_soft_delete` | `PASS` *(evolución a índice único parcial `WHERE is_active = true` en `015`)* |
| BR-11 | Alerta de vencimiento `<= 15 días` | `inventario` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) | `HU-03` / `TC-003` | `tests/test_agente_rbac_reabastecer.py::test_consulta_vencimientos_rapida` | `PASS` |
| BR-12 | Idempotencia de comandos IA mediante `command_id` | `agente_ia` | [`entities-and-rules.md`](../02-domain/entities-and-rules.md) | `HU-09`, `HU-10` / `TC-010` | `tests/test_agente_produccion.py::test_t05_doble_confirmacion_idempotente` | `PASS` |

## Non-functional requirements (`NFR-01` .. `NFR-10`)

**Tabla 3**
*Trazabilidad de Requerimientos No Funcionales y Compuertas de Verificación*

| NFR-NN | Module | Design document | Verification gate | Status | Evidence / Gap |
|---|---|---|---|---|---|
| NFR-01 | `pos_ventas` | [`ADR-003`](../05-architecture/decisions/records/ADR-003-concurrencia-inventario-pos.md) | `tests/stress/locust_checkout_only.py` (`p95 < 300 ms` @ 50 usuarios) | `FAIL` | Benchmark canónico de 60 s: p95 `3.600 ms`, 1.264 checkouts, 0 fallos ([2026-12-03](../docs/audits/evidence/s4-6-locust-2026-12-03T002234Z_summary.md)). Diagnóstico S4-6D/G **PARCIAL**: [210210Z](../docs/audits/evidence/s4-6d-checkout-capacity-2026-12-07T210210Z.md) completó 1/10/25 usuarios con 123/227/476 respuestas y p95 94/2.800/5.100 ms; cero fallos HTTP y diez poblaciones de histogramas coincidentes por nivel. Se abortó al preparar 50 usuarios por timeout de registro. [211212Z](../docs/audits/evidence/s4-6d-checkout-capacity-2026-12-07T211212Z.md) fue interrumpida: a 10 usuarios la ventana activa se extendió a 56,71 s y p95 a 68 s; no comparable con 30 s. Docker compartido: 2 CPU/1,86 GiB, seis contenedores ajenos. No certifica 50 usuarios, producción ni causa exclusiva. Se preserva la [matriz histórica completa](../docs/audits/evidence/s4-6d-checkout-capacity-2026-12-07T195547Z.md). |
| NFR-02 | `auth_tenancy` | [`ADR-002`](../05-architecture/decisions/records/ADR-002-aislamiento-multitenant.md) | `tests/test_fase2_backend_rbac.py::test_aislamiento_multi_tenant_anti_idor` | `PASS` | `DAT-03` se cerró con migraciones `014`/`015`, aislamiento por fachada y pruebas verificadas; Run `#46940115549`. |
| NFR-03 | `pos_ventas` | [`ADR-003`](../05-architecture/decisions/records/ADR-003-concurrencia-inventario-pos.md) | `tests/test_concurrencia_real.py::test_concurrencia_dos_ventas_compitiendo_stock_uno` + `tests/integration/postgres/` | `PASS` | Verificado contra PostgreSQL 16 en Run `#45914762624`. |
| NFR-04 | whole artifact | [`rest-conventions.md`](../07-api/rest-conventions.md) · [`observability.md`](../13-operations/observability.md) | Health/readiness, métricas y monitor 99.5% uptime | `PARTIAL` | `/health/live`, `/health/ready` y política Redis/métricas están verificadas en S4-5; monitor externo de uptime en producción continúa `NO VERIFICADO`. |
| NFR-05 | `auth_tenancy` | [`rest-conventions.md`](../07-api/rest-conventions.md) | `tests/test_auth.py::test_me_sin_token` + `test_store_journey_e2e.py` | `PASS` | Run `#45914762624`. |
| NFR-06 | `agente_ia` | [`overview.md`](../01-context/overview.md) | `tests/test_llm_provider_smoke.py::test_telemetry_exact_semantics` + benchmark sintético fechado | `PARTIAL` | Objetivo aprobado: p95 STT `<5 s` incluyendo red/proveedor. Telemetría `PASS`; medición real queda pendiente de S4-6 y no se infiere de CI. |
| NFR-07 | whole artifact | [`modular-monolith.md`](../05-architecture/modular-monolith.md) | `.github/workflows/ci.yml` (`--cov-fail-under=80` y `pos_ventas >= 90%`) | `PASS` | [Run #47922220750](https://github.com/Tomasberserk/GESTION_INVENTARIO_INTELIGENTE/actions/runs/47922220750), `d9a17f5`: `84.61%` global y `95%` POS; 223 passed, 0 skipped; artefacto `backend-coverage-xml` (16106525410). |
| NFR-08 | whole artifact | [`local-setup.md`](../10-devops/local-setup.md) | Timed onboarding `< 1 h` usando `make dev` o `dev.ps1` | `NO VERIFICADO` | Guía presente, pero sin registro cronometrado de instalación desde cero por un tercero. |
| NFR-09 | whole artifact | [`observability.md`](../13-operations/observability.md) | Logging JSON, métricas Prometheus y pruebas de seguridad | `PASS` | S4-5 incorporó contadores/histogramas y probes; verificado en Run `#46940115549`. |
| NFR-10 | whole artifact | [`scope.md`](../01-context/scope.md) | `frontend/tests/voice/lateResponse.test.mjs`, Playwright `360×800` y Lighthouse `>= 90` | `PASS` *(público CI)* / `PARTIAL` *(autenticado local)* | Run `#46019358053`: Voice `4/4`, Playwright público `3 passed / 1 skipped`, Lighthouse `95/90/90`, artefacto `frontend-mobile-qa-evidence` (`id: 15206887974`); autenticado `4 passed` local. |

*Nota.* Fuente: Elaboración propia con base en evidencia CI verificable vigente (2026-12-02).

## Gaps

- **GAP-01 (Closed — Structural Mapping):** `HU-01..HU-12`, `BR-01..BR-12` y `NFR-01..NFR-10` están mapeados en esta matriz sin requisitos huérfanos.
- **GAP-02 (Closed in CI — Run `#45914762624`):** `tests/integration/postgres/test_concurrencia_postgres.py` ya se ejecuta contra `postgres:16-alpine` en `.github/workflows/ci.yml` (`0 skipped`).
- **GAP-03 (Closed — DAT-03):** `ADR-006`, las migraciones `014`/`015`, snapshots y fronteras de tenancy están implementados y cubiertos antes de S4-5; su evidencia vigente es Run `#46940115549`.
- **GAP-04 (Open — Verification and Performance):** `NFR-01` sigue `FAIL`. S4-6D/G separó conexión y SQL, pero la matriz quedó parcial por timeout de preparación y una ventana posterior excesiva. En el nivel válido de 25 usuarios las cotas p95 son pre-auth 2.500 ms, auth/conexión 1.000 ms y SQL DBAPI 250 ms. No se suman ni restan cotas, ni se atribuye todo el retraso al pool/SQL. Antes de optimizar se necesita una corrida estable de la matriz en recursos controlados; después, el benchmark canónico 50 usuarios/60 s. `NFR-04`, `NFR-06`, `NFR-08` y los demás gaps conservan sus estados previos.

---

**Related:** [`./user-stories.md`](./user-stories.md) · [`./non-functional.md`](./non-functional.md) · [`../docs/audits/MATRIZ_EVIDENCIA_GOBERNANZA.md`](../docs/audits/MATRIZ_EVIDENCIA_GOBERNANZA.md)
