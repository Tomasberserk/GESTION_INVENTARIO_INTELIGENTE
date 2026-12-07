# S4-6D Checkout Capacity Profile Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local-only, phase-aware capacity profile that identifies the
next justified NFR-01 optimisation without weakening checkout correctness.

**Architecture:** Keep the canonical 50-user benchmark immutable and add a
separate runner for the `workers × users` diagnostic matrix. It snapshots
Prometheus metrics around each measured interval, subtracts cumulative buckets,
and writes dated evidence without credentials or PII.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, prometheus-client, Locust,
Uvicorn, PostgreSQL 16, pytest.

**Spec:** `docs/superpowers/specs/2026-12-06-s4-6d-checkout-capacity-profile-design.md`

## Global Constraints

- Local/test-only host and PostgreSQL; never load or version `.env`.
- NFR-01 remains strict: `p95 <300 ms` at 50 virtual users; `300 ms` is FAIL.
- Preserve `SELECT ... FOR UPDATE`, tenancy, snapshots and one atomic commit.
- Histogram labels are finite constants; no UUID, tenant, product, email, JWT,
  request body or dynamic route label may be emitted.
- S4-6D diagnoses only; no Render change or optimisation reaches `dev`/`main`
  without a separate approved decision.

## Review Focus

- A profile target or database URL outside localhost/test scope must fail before
  an API process or request starts — Task 2 test.
- The canonical runner must still reject any user count other than 50 — Task 2
  test.
- Per-level percentile calculations must use metric deltas, not cumulative
  process counters. With two Uvicorn workers, phase/auth fields must be `N/D`
  because a single in-memory `/metrics` scrape cannot aggregate both workers —
  Task 1/3 tests.
- Authentication timing must be emitted only for the canonical POS POST route
  and never contain user data — Task 1 test.
- The runner must terminate only the Uvicorn process it launched, even when a
  level fails — Task 2 test.

---

### Task 1: Delta-safe checkout telemetry

**Files:**
- Modify: `app/platform/metrics.py`
- Modify: `app/dependencies.py`
- Create: `tests/unit/test_checkout_capacity_metrics.py`
- Modify: `tests/unit/test_checkout_phase_metrics.py`

**Interfaces:**
- Produces `record_checkout_auth_duration(elapsed_seconds: float) -> None`.
- Produces `checkout_metric_snapshot(metrics: str) -> CheckoutMetricSnapshot`.
- Produces `checkout_metric_delta(before: CheckoutMetricSnapshot, after: CheckoutMetricSnapshot) -> CheckoutMetricSnapshot`.

- [x] Write RED tests proving the auth histogram is unlabelled, records only
  `POST /api/v1/ventas/{empresa_id}`, rejects negative bucket deltas and keeps
  the existing four phase labels unchanged.
- [x] Run RED: `pytest tests/unit/test_checkout_capacity_metrics.py -v`.
- [x] Add the finite auth histogram, dependency timer and snapshot/delta parser;
  observe only after an authentication dependency finishes and preserve all
  existing authorization errors.
- [x] Run GREEN plus `ruff check app/platform/metrics.py app/dependencies.py tests/unit/test_checkout_capacity_metrics.py`.

**Resultado Task 1 (2026-12-06):** RED por interfaces inexistentes
(`is_checkout_post_route`); GREEN `4 passed` junto a la regresión de fases,
Ruff y `compileall`. La suite completa local se detuvo sin progreso tras 60 s
en el límite Windows/Proactor conocido; CI Linux queda como certificación
integral de regresión.

### Task 2: Protected capacity-profile runner

**Files:**
- Create: `scripts/run_s4_6_capacity_profile.py`
- Modify: `scripts/run_s4_6_locust.py` only to expose safe reusable helpers
- Create: `tests/audit/test_s4_6_capacity_profile.py`

**Interfaces:**
- Produces `validate_profile_matrix(users: tuple[int, ...], workers: tuple[int, ...]) -> None` accepting exactly `(1, 10, 25, 50)` and `(1, 2)`.
- Produces `launch_local_uvicorn(port: int, workers: int, database_url: str) -> subprocess.Popen[str]`.
- Produces `run_profile_matrix(...) -> Path` with dated CSV/Markdown evidence.

- [x] Write RED tests for off-local target rejection, fixed matrix validation,
  temporary fixture cleanup, child-PID-only termination and canonical runner’s
  unchanged 50-user guard.
- [x] Run RED: `pytest tests/audit/test_s4_6_capacity_profile.py -v`.
- [x] Implement the runner: use a local free port, launch Uvicorn only after
  validating the test database, wait on `/health/live`, provision fixtures
  before each measured run, snapshot metrics before/after Locust, and terminate
  only its own child process in `finally`.
- [x] Run GREEN plus `ruff check scripts/run_s4_6_capacity_profile.py scripts/run_s4_6_locust.py tests/audit/test_s4_6_capacity_profile.py`.

**Resultado Task 2 (2026-12-06):** RED por interfaz inexistente;
GREEN `8 passed` para seguridad/orquestación y luego `13 passed` al integrar
telemetría. El runner crea/termina exclusivamente sus hijos Uvicorn y limpia
cada fixture temporal. La comparación de dos workers reporta solo p95 HTTP;
las métricas de fase/auth quedan `N/D` por registros en memoria independientes.

### Task 3: Evidence contract and controlled matrix execution

**Files:**
- Modify: `scripts/run_s4_6_capacity_profile.py`
- Modify: `tests/audit/test_s4_6_capacity_profile.py`
- Create: `docs/audits/evidence/s4-6d-checkout-capacity-<UTC>.{csv,md}` (generated)

**Interfaces:**
- Evidence CSV columns: `workers,users,requests,failures,rps,p50_ms,p95_ms,auth_p95_bound_ms,tenancy_p95_bound_ms,sale_initialize_p95_bound_ms,stock_lock_p95_bound_ms,commit_p95_bound_ms`; las columnas de fase/auth son `N/D` con dos workers.
- Evidence Markdown records environment limits and only facts measured by the
  matrix; it reports NFR-01 status for the 50-user rows.

- [ ] Write RED parser tests using deterministic Locust CSV and Prometheus
  snapshots; assert `p95 == 300` is FAIL and snapshots cannot leak tokens.
- [ ] Run RED: `pytest tests/audit/test_s4_6_capacity_profile.py -k evidence -v`.
- [ ] Implement CSV/Markdown serialization and execute the local matrix using
  a dedicated test database. Preserve all raw Locust artefacts that contain no
  credentials and delete all temporary fixtures.
- [ ] Run GREEN, `compileall`, `lint-imports`, `git diff --check`, then record
  measured values without claiming an unproved cause.

### Task 4: Decision handoff for the single optimisation

**Files:**
- Modify: `PLAN_ACTIVO.md`
- Modify: `docs/IA_BITACORA.md`
- Modify: `04-requirements/traceability-matrix.md`

- [ ] Record the matrix, its limitations and one data-supported recommendation.
- [ ] Keep NFR-01 as `FAIL` unless a new canonical 50-user/60-second benchmark
  is strictly below 300 ms.
- [ ] Request team approval before a worker, pool, query or index change; do
  not implement more than one optimisation in that follow-up task.

## Continuación aprobada S4-6D/F — observación verificable

Las Tasks 3/4 anteriores se ejecutaron mediante la continuación Docker privada
documentada en `2026-12-06-s4-6d-docker-internal-profile.md` y `PLAN_ACTIVO.md`.
La primera matriz se conserva como evidencia histórica; no se reemplazan sus
valores faltantes por datos nuevos.

- [x] Reproducir por HTTP la falta de auth: venta y JWT inválido fallan las
  aserciones de incremento, mientras los alias se excluyen correctamente.
- [x] Corregir selección de ruta y registrar preparación previa mediante
  `checkout_pre_auth_duration_seconds`, sin cambiar el contrato de checkout.
- [x] Guardar snapshots filtrados, calcular deltas y agregar pre-auth a la
  matriz; verificar `pytest tests/audit/test_s4_6_capacity_profile.py tests/unit/test_checkout_capacity_metrics.py -q`.
- [x] Verificar la integración HTTP y suite completa con PostgreSQL efímero:
  `pytest tests -q -ra --cov=app --cov-fail-under=80` y
  `coverage report --include=app/pos_ventas/* --fail-under=90`, con migraciones
  previas y archivos de auditoría montados; preservar XML/JUnit.
  Resultado: `205 passed`, 0 fallos/skips; cobertura global `84,38 %`, POS `95 %`;
  `docs/audits/evidence/s4-6f-regression-2026-12-07-{junit,coverage}.xml`.
- [x] Ejecutar `docker compose -p gestion_s4_6d -f docker-compose.s4-6d.yml up --abort-on-container-exit --exit-code-from capacity-profile`;
  retirar el entorno con `down --volumes --remove-orphans` en `finally`.
- [x] Recalcular cotas desde snapshots, documentar evidencia y límites en
  trazabilidad/observabilidad/bitácora, y dejar la feature para revisión.

Resultado S4-6D/F: ocho niveles completados con 0 fallos HTTP reportados y
limpieza verificada. Matriz `s4-6d-checkout-capacity-2026-12-07T195547Z.md`:
p95 a 50 usuarios `2.000/3.300 ms` (1/2 workers); 24 cotas internas recalculadas
desde los 8 snapshots. Auth ya tiene datos; sus muestras no constituyen una
cohorte idéntica a HTTP por solicitudes en curso al finalizar. Docker compartido
con seis contenedores ajenos, 2 CPU/1,86 GiB. Próximo candidato: separar espera de
conexión/SQL dentro de auth y estabilizar la ventana antes de optimizar. NFR-01
sigue `FAIL`; no hubo push ni promoción. Segunda revisión IA: 0 críticos y
0 importantes; corregida la advertencia del generador y `13 passed` finales.
Faltan aceptación humana y CI remoto.

## Self-review

### Continuación S4-6D/G — resultado parcial 2026-12-07

- [x] Diagnóstico opt-in conexión/ORM/SQL con contextos aislados y etiquetas fijas.
- [x] Reloj monotónico, drenaje idempotente de 45 s, watchdog y validación de
  duración/poblaciones; 31 pruebas dirigidas finales en verde, Ruff/compileall,
  ocho contratos de imports y revisión independiente sin bloqueantes.
- [ ] Completar ocho niveles de carga: la [matriz parcial 210210Z](../../audits/evidence/s4-6d-checkout-capacity-2026-12-07T210210Z.md)
  verifica 1/10/25 usuarios, pero un timeout de preparación bloqueó 50.
  El [intento 211212Z](../../audits/evidence/s4-6d-checkout-capacity-2026-12-07T211212Z.md)
  registra la ventana excesiva, su exclusión y detención explícita.
- [x] Certificar la revisión publicada en CI Linux de la PR #2 hacia dev:
  [Run #47922220750](https://github.com/Tomasberserk/GESTION_INVENTARIO_INTELIGENTE/actions/runs/47922220750),
  commit `d9a17f5`, 223 passed, cero fallos/skips; global 84,61% y POS 95%.
  Backend, frontend y Docker verdes; deploy omitido por ser PR. La ampliación
  HTTP local se interrumpió en Windows y no se declara exitosa.

Publicación ejecutada en feature, sin merge. NFR-01 permanece FAIL histórico.
Bitácora y estados vigentes: `docs/IA_BITACORA.md` y `PLAN_ACTIVO.md`.

- Spec coverage: Tasks 1–3 produce the protected measurements and evidence;
  Task 4 preserves governance and separates diagnosis from optimisation.
- Type consistency: Task 1 exports snapshots consumed by Task 2/3; Task 2
  writes the evidence schema asserted in Task 3.
- Review focus: each listed failure mode is owned by a named Task 1–3 test.
- Proportion: the plan fixes names, files, safety boundaries and verifications
  without prescribing an optimisation before evidence exists.
