# Matriz de Evidencia y Gobernanza — Gestión Neiva MVP

- **Fecha de corte:** 2026-12-02
- **Base certificada:** GitHub Actions Run [`#46940115549`](https://github.com/Tomasberserk/GESTION_INVENTARIO_INTELIGENTE/actions/runs/46940115549), commit `20360ed`.
- **Rama de trabajo de cierre:** `codex/s4-6-cierre-mvp`, creada desde `dev`; la promoción a `main` requiere auditoría independiente y CI verde.
- **Marco:** *Monolith Governance Framework v2.1.0*.

> **Regla de veracidad:** `PASS` exige comando reproducible, artefacto, captura o
> Run CI. `PARTIAL` conserva una brecha explícita. `FAIL` contradice el código o
> contrato. `NO VERIFICADO` significa que no existe evidencia ejecutable.

## Estado por documentación canónica

| Documento/área canónica | Estado | Evidencia vigente | Brecha o siguiente acción |
|---|---:|---|---|
| `AGENTS.md` y `00-governance/git-conventions.md` | `PARTIAL` | Política formal `feature → dev → main` aplicada para S4-6. | Configurar protección remota de ramas y PRs antes del primer despliegue. |
| `00-sdd-guide.md` | `PARTIAL` | Catálogo actualizado a migraciones `001`–`015`, ADR-006 y Gate 4 de estabilización. | Gate 4 no cierra hasta concluir esta evidencia S4-6. |
| `04-requirements/` | `PARTIAL` | Trazabilidad de HU/BR/NFR y Run `#46940115549`. | NFR-01, NFR-06, NFR-08 y evidencia Excel/demostración conservan sus brechas. |
| `05-architecture/` y ADR-001..004/006 | `PASS` | Fronteras de módulos verificadas por 8 contratos `lint-imports`; ADR-006 implementado. | ADR-005 Flutter sigue fuera de alcance del MVP. |
| `06-data/` | `PASS` | Migraciones `001`–`015`, aislamiento tenancy y snapshots históricos implementados antes de S4-5. | Repetir evidencia de rollback dentro de la corrida final S4-6. |
| `07-api/` | `PARTIAL` | OpenAPI 3.1 y diff reproducible en [`2026-12-02-openapi-diff.json`](./evidence/2026-12-02-openapi-diff.json). | 19 rutas canónicas y varias respuestas/esquemas expuestos no están alineados con el YAML; no se sobrescribe el contrato automáticamente. |
| `10-devops/` | `PARTIAL` | Docker se construye en CI; deployment se limita a tags `v*.*.*`; Render auto-deploy está desactivado. | No hay despliegue de producción configurado ni URL pública aprobada. |
| `11-quality/` | `PARTIAL` | `165 passed`, cobertura global `83.99%`, `pos_ventas` `95%`, E2E y pruebas frontend verdes en Run `#46940115549`; Locust checkout-only local fechado con PostgreSQL 16 completó 1,264 ventas sin fallos. | NFR-01 permanece `FAIL`: p95 HTTP `3,600 ms` frente a `<300 ms`; requiere decisión humana de riesgo u optimización basada en perfil. |
| `13-operations/` | `PARTIAL` | Métricas Prometheus, correlación, `/health/live`, `/health/ready` y política Redis verificadas en S4-5. | Uptime de producción y latencia real STT siguen sin medir. |
| `docs/audits/GUIA_DEMO_TENDERO_MVP.md` | `PARTIAL` | Guion automatizado y pruebas previas disponibles. | Faltan capturas autenticadas fechadas de escritorio y 360×800. |
| `docs/IA_BITACORA.md` | `PASS` | Historial cronológico de la intervención IA y validación humana. | Registrar las tareas S4-6 únicamente tras ejecutar sus comandos. |

## Evidencia ejecutable certificada

| Control | Estado | Referencia |
|---|---:|---|
| Ruff, compilación y límites modulares | `PASS` | Run `#46940115549`: `ruff`, `compileall` y 8 contratos `lint-imports` verdes. |
| Migraciones PostgreSQL | `PASS` | Run `#46940115549`: PostgreSQL 16 y `alembic upgrade head` hasta `015`. |
| Pytest y cobertura | `PASS` | `165 passed, 0 failed, 0 skipped`; `83.99%` global; `95%` en `app/pos_ventas/*`; artefacto `backend-coverage-xml`. |
| E2E y frontend | `PASS` | Simulación E2E, Voice FSM, build y pruebas móviles/Lighthouse verdes en CI. |
| Empaquetado Docker | `PASS` | Job package construyó imagen Linux con `python:3.12-slim`. |
| Despliegue | `PARTIAL` | Workflow autorizado solo por tag de versión; no se ejecutó ni se declara producción desplegada. |
| Contrato OpenAPI | `PARTIAL` | Comparación S4-6 reproducible detecta deriva; archivo YAML permanece intacto. |
| Carga Locust | `FAIL` | Corrida checkout-only local de 50 usuarios/60 s, 1,264 ventas y 0 fallos; p95 HTTP `3,600 ms` frente a la meta `<300 ms`. Evidencia: [`summary`](./evidence/s4-6-locust-2026-12-03T002234Z_summary.md). |
| Latencia STT | `NO VERIFICADO` | S4-6 medirá audio sintético contra proveedor ya configurado; p95 objetivo `<5 s`. |
| Recorrido visual autenticado | `NO VERIFICADO` | S4-6 capturará evidencia sintética sin PII ni tokens. |

## Documentación histórica y limpieza controlada

Los informes de auditoría y pruebas anteriores se **conservan** como histórico; no son
fuente de verdad para el MVP actual. El inventario detallado
[`INVENTARIO_DOCUMENTAL_S4-6.md`](./INVENTARIO_DOCUMENTAL_S4-6.md) clasifica cada
familia documental y propone acciones sin borrar archivos. Toda eliminación requiere
referencias sustituidas, confirmación humana y un commit independiente.

**Referencias:** [`INFORME_AUDITORIA_MVP_2026-11-21.html`](./INFORME_AUDITORIA_MVP_2026-11-21.html) · [`GUIA_DEMO_TENDERO_MVP.md`](./GUIA_DEMO_TENDERO_MVP.md) · [`../IA_BITACORA.md`](../IA_BITACORA.md) · [`../../04-requirements/traceability-matrix.md`](../../04-requirements/traceability-matrix.md)
