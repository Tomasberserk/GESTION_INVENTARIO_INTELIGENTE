# Plan S4-6 — Cierre MVP y paquete de sustentación gobernado

**Diseño vinculante:** `docs/superpowers/specs/2026-12-02-s4-6-cierre-mvp-gobernanza-design.md`
**Rama de trabajo:** `Tomasberserk/s4-6-cierre-mvp` desde `dev`
**Promoción:** revisión + CI verde hacia `dev`; promoción auditada de `dev` hacia `main`.

## Reglas globales

- Solo datos, servicios y PostgreSQL locales/sintéticos; jamás producción.
- No leer, imprimir ni versionar secretos o `.env`.
- Corregir documentos canónicos; conservar historia con aviso de vigencia; no borrar candidatos sin inventario, referencias y aprobación humana.
- ADR-001..004 y ADR-006 son aceptados; ADR-005, factory y Flutter están fuera del MVP.
- Migraciones documentadas `001`..`015`; NFR-06 p95 `<5 s` incluyendo red/proveedor.

## Tarea 1 — Contrato OpenAPI y mapa documental — COMPLETADA LOCALMENTE

**Archivos:**
- Crear `scripts/verify_openapi_contract.py` y `tests/audit/test_s4_6_contract_evidence.py`.
- Modificar canónicos: `00-sdd-guide.md`, `07-api/README.md`, `04-requirements/traceability-matrix.md`, `docs/audits/MATRIZ_EVIDENCIA_GOBERNANZA.md`.
- Crear `docs/audits/INVENTARIO_DOCUMENTAL_S4-6.md` con clasificación `CANÓNICO`, `HISTÓRICO`, `DUPLICADO A CONSOLIDAR`, `CANDIDATO A RETIRO`, referencias y acción. No elimina nada.

- [x] Escribir test RED que compare rutas, métodos, respuestas/códigos y esquemas; el test prueba que el YAML no se modifica.
- [x] Implementar diff determinista de `app.openapi()` contra `openapi-spec.yaml`, con `missing_in_yaml`, `missing_in_live`, `method_mismatch`, `response_mismatch`.
- [x] Ejecutar GREEN y producir `docs/audits/evidence/2026-12-02-openapi-diff.json`.
- [x] Inventariar y reconciliar documentos canónicos con Run `#46940115549`, 15 migraciones, ADR aceptados, Docker y despliegue por tag.
- [x] Incorporar en `AGENTS.md` y `00-governance/git-conventions.md` la política feature → dev → main, con revisión/CI antes de promoción; no se cambió la historia de `main`.
- [x] Verificar: `pytest tests/audit/test_s4_6_contract_evidence.py -q` (`5 passed`), `ruff check` y `git diff --check` (2026-12-02). El comparador devuelve `1` de forma intencional mientras la deriva documentada persista.

## Tarea 2 — Carga sintética Locust

- [x] Alinear `tests/stress/locustfile.py` a `/api/v1` mediante RED → GREEN.
- [x] Crear preflight local que rechace hosts no locales, exija `DATABASE_URL` de prueba explícita y ejecute smoke registro → producto → venta antes de Locust.
- [x] Registrar CSV/HTML/Markdown fechado con usuarios, duración, p95, errores y estado real frente a NFR-01 `<300 ms`.

**Resultado (2026-12-02):** corrida local sintética completa de 60 s con 50 usuarios,
PostgreSQL 16 temporal y API temporal, sin acceso a tiendas reales. El smoke pasó y se
registraron `1,292` solicitudes con `0` fallos. El checkout POS tuvo `294` solicitudes y
p95 de `1,000 ms`; por tanto **NFR-01 = FAIL** frente a `<300 ms`. Evidencia fuente:
`docs/audits/evidence/s4-6-locust-2026-12-02T201337Z_{stats.csv,html,summary.md}`.
La tarea de medición está terminada, pero S4-6 y el MVP no pueden declarar la compuerta
de rendimiento como aprobada hasta remediar y repetir la medición.

### Tarea 2B — Perfil de checkout puro (implementado; NFR-01 permanece FAIL)

**Diseño vinculante:** `docs/superpowers/specs/2026-12-02-nfr01-checkout-profiling-design.md`.
**Plan ejecutable:** `docs/superpowers/plans/2026-12-02-nfr01-checkout-profiling.md`.

- [x] Escribir RED para el histograma de fases con labels fijos, sin PII, y para el escenario Locust que solo registra ventas.
- [x] Implementar fixtures temporales sintéticas, preaprovisionadas antes de Locust, y el benchmark de checkout-only de 50 usuarios/60 s.
- [x] Medir p95 HTTP y p95 por fase; producir artefactos fechados y mantener NFR-01 en `FAIL` sin optimización especulativa.
- [x] Registrar TDD, evidencia y uso de IA en `PLAN_ACTIVO.md`, `docs/IA_BITACORA.md` y matriz de trazabilidad antes de revisión independiente.

**Resultado:** 50 usuarios/60 s, `1,264` checkout-only, 0 fallos y p95 HTTP
`3,600 ms`; cotas p95 de fase: `100 ms` tenancy, `100 ms` sale_initialize,
`100 ms` stock_lock, `300 ms` commit. Fuente:
`docs/audits/evidence/s4-6-locust-2026-12-03T002234Z_summary.md`.

## Tarea 3 — Medición STT

- [ ] RED → GREEN de percentil, redacción y borrado de audio temporal.
- [ ] Usar WAV español sintético y proveedor configurado sin inspeccionar secretos; registrar `NO VERIFICADO` si falla/no hay cuota.
- [ ] Actualizar requisito/observabilidad con p95 real frente a `<5 s`.

## Tarea 4 — Demo tendero

- [ ] Validar `/health/ready`; ejecutar datos sintéticos (stock `25 → 21`, total `18000`, dashboard y logout).
- [ ] Capturar escritorio y móvil autenticado `360 × 800` con índice/huellas sin PII ni tokens.

## Tarea 5 — Consolidación

- [ ] Crear informe HTML solo desde evidencia fuente, con brechas explícitas.
- [ ] Reconciliar SDD, matriz, bitácora y plan; archivar Sprint 4 solamente tras evidencia completa.
- [ ] Ejecutar ruff, boundaries, pytest+cobertura, comparador, Docker, móvil y `git diff --check`.
- [ ] Revisión independiente; PR feature → `dev`, CI verde; luego PR auditada `dev` → `main`.
