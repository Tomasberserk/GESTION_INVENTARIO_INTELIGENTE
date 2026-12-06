# NFR-01 Checkout Profiling Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Produce a safe, checkout-only benchmark that identifies the dominant
latency phase behind NFR-01 without weakening ACID, tenancy, or the `<300 ms`
target.

**Architecture:** Add one finite-label Prometheus histogram to the existing
platform registry and measure four bounded sections inside `execute_checkout`.
The S4-6 runner preprovisions synthetic fixtures before Locust, writes them to
a temporary ignored file, and a dedicated Locust scenario measures only
checkout. A summary combines route p95 and phase-bucket evidence.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy, prometheus-client, Locust,
pytest, PostgreSQL 16 local temporary container.

**Spec:** `docs/superpowers/specs/2026-12-02-nfr01-checkout-profiling-design.md`

## Global Constraints

- Host and PostgreSQL must remain local/test-only; never read or version `.env`.
- Keep NFR-01 at checkout p95 `<300 ms`, and write `FAIL` when evidence says so.
- Labels are only `tenancy`, `sale_initialize`, `stock_lock`, `commit`; no PII,
  UUID, tenant, token, product, request body, or dynamic route label.
- Do not remove `SELECT ... FOR UPDATE`, tenancy validation, snapshots, or ACID
  transaction semantics.
- Update `PLAN_ACTIVO.md`, `docs/IA_BITACORA.md`, traceability and evidence;
  no commit or promotion without the human's explicit authorization.

## Review Focus

- Fixture file containing a token is created only beneath the OS temporary
  directory and deleted on success or failure — tested in Task 2.
- Empty/malformed fixture input must stop the checkout-only Locust run rather
  than silently emit no sales — tested in Task 2.
- Histogram labels cannot expand beyond the fixed four phases — tested in Task 1.
- A failed sale must not emit a `commit` observation as a successful persisted
  phase — tested in Task 1.
- Benchmark summary must distinguish missing phase metrics from zero latency and
  report NFR-01 `FAIL` rather than infer `PASS` — tested in Task 3.

---

### Task 1: Finite checkout-phase telemetry

**Estado:** completada localmente el 2026-12-02 (`RED` por import ausente;
`GREEN` = `1 passed`; Ruff y compileall verdes).

**Files:**
- Modify: `app/platform/metrics.py`
- Modify: `app/pos_ventas/internal/service.py`
- Create: `tests/unit/test_checkout_phase_metrics.py`

**Interfaces:**
- Produces `record_checkout_phase_duration(phase: CheckoutPhase, elapsed_seconds: float) -> None`.
- `CheckoutPhase` is constrained to exactly `tenancy`, `sale_initialize`,
  `stock_lock`, `commit`.
- Task 3 consumes `checkout_phase_duration_seconds_bucket` from `/metrics`.

- [x] **Step 1: Write failing metrics tests**

Assert directly against the dedicated registry that
`checkout_phase_duration_seconds` only accepts the four fixed labels. Inspect
the checkout source to pin the ordering `db.commit()` before the `commit`
observation; the existing persisted-sale integration test remains its business
behavior coverage.

- [x] **Step 2: Run RED**

Run: `pytest tests/unit/test_checkout_phase_metrics.py -v`

Expected: FAIL because the histogram/phase recorder does not exist.

- [x] **Step 3: Implement finite-label phase timing**

Add the dedicated histogram and recorder in `app/platform/metrics.py`. In
`execute_checkout`, use `time.perf_counter()` around exactly: active-company
validation, sale object + flush, each ordered stock deduction as one aggregate
phase, and successful `db.commit()`. Observe `commit` only after it returns.

- [x] **Step 4: Run GREEN and regression gates**

Run: `pytest tests/unit/test_checkout_phase_metrics.py -v`

Expected: PASS. Then run `ruff check app/platform/metrics.py app/pos_ventas/internal/service.py tests/unit/test_checkout_phase_metrics.py`.

### Task 2: Checkout-only fixture and Locust scenario

**Files:**
- Create: `tests/stress/locust_checkout_only.py`
- Modify: `scripts/run_s4_6_locust.py`
- Modify: `tests/audit/test_s4_6_locust_contract.py`
- Modify: `tests/audit/test_s4_6_locust_preflight.py`

**Interfaces:**
- Produces `create_checkout_fixtures(target: str, count: int, fixture_path: Path) -> None`.
- Produces `cleanup_fixture_file(fixture_path: Path) -> None`.
- Locust receives `S4_6_LOCUST_FIXTURE` and loads synthetic `token`,
  `empresa_id`, `producto_id` records without printing them.
- Task 3 invokes the runner, cuyo escenario NFR-01 es únicamente `checkout-only`.

- [x] **Step 1: Write failing safety and scenario tests**

Assert fixture paths resolve under `tempfile.gettempdir()`, cleanup executes in
`finally`, the scenario issues only named `POST /api/v1/ventas/:empresa_id`,
and malformed/missing fixtures cause an explicit failure.

- [x] **Step 2: Run RED**

Run: `pytest tests/audit/test_s4_6_locust_contract.py tests/audit/test_s4_6_locust_preflight.py -v`

Expected: FAIL because checkout-only fixture support is absent.

- [x] **Step 3: Implement fixture lifecycle and scenario**

Preprovision 50 independent synthetic admin/company/product records before
Locust. Store only required returned tokens/UUIDs in an OS-temporary JSON file;
use `try/finally` to erase it. `locust_checkout_only.py` cycles fixtures and
posts one-item sales with high stock; no registration, catalog, dashboard, or
report task is measured.

- [x] **Step 4: Run GREEN**

Run: `pytest tests/audit/test_s4_6_locust_contract.py tests/audit/test_s4_6_locust_preflight.py -v`

Expected: PASS. Run Ruff on all modified runner/scenario/test files.

### Task 3: Phase-aware evidence and controlled local run

**Files:**
- Modify: `scripts/run_s4_6_locust.py`
- Modify: `tests/audit/test_s4_6_locust_preflight.py`
- Create: `docs/audits/evidence/s4-6-checkout-only-<UTC>_{stats.csv,html,summary.md}` (generated)
- Modify: `04-requirements/traceability-matrix.md`
- Modify: `PLAN_ACTIVO.md`
- Modify: `docs/IA_BITACORA.md`

**Interfaces:**
- Consumes Locust aggregate checkout row and `/metrics` text after the run.
- Produces Markdown fields `checkout_p95_ms`, `phase_p95_ms`, `request_count`,
  `failure_count`, `nfr01_status`, and an evidence link list.

- [x] **Step 1: Write failing evidence-parser tests**

Provide deterministic CSV/Prometheus snippets. Assert p95 values are extracted
per phase; missing checkout/phase data raises a clear error; `300` is `FAIL`
because NFR-01 is strictly `<300`.

- [x] **Step 2: Run RED**

Run: `pytest tests/audit/test_s4_6_locust_preflight.py -k phase_summary -v`

Expected: FAIL because the parser and strict threshold evaluator do not exist.

- [x] **Step 3: Implement summary and execute isolated run**

Use the existing safe temporary PostgreSQL/API procedure. Run 50 users for 60
seconds, collect Locust CSV/HTML, fetch local `/metrics`, write summary, and
always remove fixture/token material and stop only resources created by this
run.

- [x] **Step 4: Verify and document result**

Run the targeted tests, `ruff`, `compileall`, `lint-imports`, `git diff --check`,
then record the measured PASS/FAIL and phase-dominance conclusion in canonical
documentation and the IA bitácora.

**Resultado (2026-12-03 UTC):** checkout-only produjo `1,264` ventas sin fallos
durante 60 s con 50 usuarios. El p95 HTTP fue `3,600 ms`, por lo cual
**NFR-01 = FAIL**. Las cotas p95 de las fases instrumentadas fueron `100 ms`
para `tenancy`, `sale_initialize` y `stock_lock`, y `300 ms` para `commit`.
El perfil no permite atribuir la brecha restante a una fase instrumentada, así
que no se aplicó optimización especulativa. Evidencia:
`docs/audits/evidence/s4-6-locust-2026-12-03T002234Z_{stats.csv,html,summary.md}`.

### Task 4: Final regression and review handoff

**Files:**
- Modify only documentation/status files from Task 3 if verification reveals a discrepancy.

- [ ] **Step 1: Run quality gates**

Run: `pytest tests -q --cov=app --cov-fail-under=80`,
`coverage report --include="app/pos_ventas/*" --fail-under=90`, `lint-imports`,
and `git diff --check`.

**Resultado local parcial:** las pruebas dirigidas del cambio aprobaron
`13 passed`; Ruff, `lint-imports` (8 contratos), `compileall` y
`git diff --check` se ejecutaron. La suite completa con cobertura quedó
bloqueada localmente por el mismo proceso Windows/Proactor visto durante el
uso de `TestClient`; tras más de tres minutos sin progreso se detuvieron solo
los procesos de pytest creados para esa ejecución. No se declara esta
compuerta aprobada: CI Linux debe certificarla antes de una promoción.

- [ ] **Step 2: Record scope and request independent review**

Keep S4-6 open until NFR-01 is evidenced `PASS` or a human accepts an explicit
performance-risk decision. Record all AI assistance and leave the feature
branch ready for review; do not promote it automatically.

## Self-review

- Spec coverage: Tasks 1–3 cover fixed phase metrics, isolated fixtures,
  checkout-only measurement and honest PASS/FAIL; Task 4 verifies regression
  and governance.
- Type consistency: Task 1 supplies the four phase metric; Task 3 consumes it.
  Task 2 supplies a temporary fixture consumed by its dedicated Locust file.
- Review focus: Each listed risk is assigned to Task 1, 2 or 3 tests.
- Proportion: The plan specifies interfaces/tests rather than implementation
  bodies and keeps performance optimisation out of scope pending evidence.
