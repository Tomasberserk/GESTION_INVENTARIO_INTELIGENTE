# S4-6D/E Docker-Internal Capacity Profile Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Execute the approved S4-6D capacity matrix in an isolated Docker
network when Windows cannot publish usable local Docker ports.

**Architecture:** A separate Compose file owns a temporary PostgreSQL 16
service and a profiler service. The profiler runs the existing Uvicorn/Locust
matrix entirely inside its own container and writes only evidence to the host.
The runner accepts the fixed Docker database hostname only behind an explicit
`--docker-internal` flag; the existing local-only behavior remains the default.

**Tech Stack:** Docker Compose, PostgreSQL 16 Alpine, Python 3.12, FastAPI,
SQLAlchemy, Alembic, Locust, Prometheus.

**Spec:** `docs/superpowers/specs/2026-12-06-s4-6d-docker-internal-profile-design.md`

## Global Constraints

- No `ports`, persistent volumes, `.env`, Render/Vercel, real data or external
  hosts; use only the fixed internal hostname `s4_6_postgres`.
- `s4_6_postgres` must use synthetic credentials, database
  `gestion_s4_6_test` and `tmpfs` storage.
- Only `docs/audits/evidence/` may leave the diagnostic containers; fixtures
  containing synthetic JWTs remain temporary and are deleted by the runner.
- NFR-01 remains `p95 < 300 ms` at 50 users; `300 ms` is `FAIL`.
- Preserve locks, tenancy, snapshots and the single atomic checkout commit.
- Two-worker phase/auth metrics remain `N/D`; only Locust HTTP p95 is compared.

## Review Focus

- A Docker hostname without `--docker-internal` must be rejected before any
  migration or process starts — Task 1 test.
- `--docker-internal` may allow only `s4_6_postgres` and a test-named
  PostgreSQL database; arbitrary Docker/remote hosts remain rejected — Task 1.
- The diagnostic Compose file must publish zero ports and retain zero database
  volumes; the normal `docker-compose.yml` stays untouched — Task 2.
- The runner image must invoke the profile as a Python module, preserving the
  `app` import root — Task 2 contract test / Task 3 execution.
- Failure or completion must run Compose `down --volumes --remove-orphans`; no
  diagnostic container survives the controlled run — Task 3 verification.

---

### Task 1: Explicit Docker-internal validation path

**Files:**
- Modify: `scripts/run_s4_6_locust.py`
- Modify: `scripts/run_s4_6_capacity_profile.py`
- Modify: `tests/audit/test_s4_6_capacity_profile.py`

**Interfaces:**
- Extends `validate_test_database_url(value: str, *, allow_docker_internal: bool = False) -> str`.
- Extends `launch_local_uvicorn(..., docker_internal: bool = False) -> subprocess.Popen[str]`.
- Extends `run_profile_matrix(..., docker_internal: bool = False) -> Path`.
- Adds CLI flag `--docker-internal` with a false default.

- [x] Write RED tests proving default validation rejects
  `postgresql://...@s4_6_postgres/...`, explicit mode accepts only
  `s4_6_postgres` plus a test-named database, and the CLI forwards the boolean
  into `run_profile_matrix`.
- [x] Run RED: `pytest tests/audit/test_s4_6_capacity_profile.py -k docker_internal -v`.
- [x] Implement the fixed-host allowlist and boolean propagation through the
  runner/migration/Uvicorn launch path. Preserve every default local-host
  rejection.
- [x] Run GREEN: `pytest tests/audit/test_s4_6_capacity_profile.py -v` and
  `ruff check scripts/run_s4_6_locust.py scripts/run_s4_6_capacity_profile.py tests/audit/test_s4_6_capacity_profile.py`.
- [ ] Commit: `feat(quality): isolate Docker-internal S4-6D runner`.

**Resultado Task 1 (2026-12-07):** RED: dos fallos esperados por la firma
ausente y el flag no reenviado. GREEN: `10 passed`; Ruff, compileall y
`git diff --check` verdes. El hostname Docker está fijado a
`s4_6_postgres`, nunca queda habilitado por defecto y no altera rutas locales.

### Task 2: Ephemeral Compose profile contract

**Files:**
- Create: `docker-compose.s4-6d.yml`
- Modify: `tests/audit/test_s4_6_capacity_profile.py`

**Interfaces:**
- Compose service `s4_6_postgres`: `postgres:16-alpine`, healthcheck, `tmpfs`,
  synthetic test environment and no `ports`/`volumes`.
- Compose service `capacity-profile`: local `build: .`, `user: "0:0"`, depends
  on healthy `s4_6_postgres`, mounts only `./docs/audits/evidence` as output,
  and invokes `python -m scripts.run_s4_6_capacity_profile --docker-internal`.

- [x] Write RED contract tests asserting the separate Compose file contains both
  fixed services, has no `ports:` or persistent database volume, uses `tmpfs`,
  and contains no production URL or `.env` reference.
- [x] Run RED: `pytest tests/audit/test_s4_6_capacity_profile.py -k compose -v`.
- [x] Add the isolated Compose file without editing `docker-compose.yml`,
  Dockerfile or deployment configuration.
- [x] Run GREEN: `pytest tests/audit/test_s4_6_capacity_profile.py -v`,
  `docker compose -f docker-compose.s4-6d.yml config`, `ruff`, `lint-imports`
  and `git diff --check`.
- [ ] Commit: `test(ops): add isolated S4-6D Compose profile`.

**Resultado Task 2 (2026-12-07):** RED: el archivo Compose no existía.
GREEN: `11 passed`; `docker compose -f docker-compose.s4-6d.yml config`, Ruff,
import-linter y `git diff --check` verdes. El comando de Task 3 fija
`-p gestion_s4_6d`, por lo que su red no se cruza con el Compose ordinario.

### Task 3: Controlled matrix execution and evidence

**Files:**
- Generate: `docs/audits/evidence/s4-6d-checkout-capacity-<UTC>.csv`
- Generate: `docs/audits/evidence/s4-6d-checkout-capacity-<UTC>.md`
- Generate: raw Locust CSV/HTML under the same evidence directory
- Modify: `PLAN_ACTIVO.md`
- Modify: `docs/IA_BITACORA.md`

**Interfaces:**
- Uses: `docker compose -p gestion_s4_6d -f docker-compose.s4-6d.yml up --build --abort-on-container-exit --exit-code-from capacity-profile`.
- Uses cleanup: `docker compose -p gestion_s4_6d -f docker-compose.s4-6d.yml down --volumes --remove-orphans`.
- Produces: eight evidence rows for `(workers, users)` in
  `{1,2} × {1,10,25,50}`.

- [ ] Execute the controlled stack; preserve its exit code while always running
  cleanup. Do not retry or alter checkout implementation based on a result.
- [ ] Verify all eight rows, NFR-01 status only at 50 users, no fixture JSON/JWT
  references in Markdown/CSV, and zero surviving `gestion_s4_6d` containers.
- [ ] Run final checks: targeted tests, `ruff`, `lint-imports`, `compileall`,
  `git diff --check`, then record only measured values and known limitations.
- [ ] Commit evidence/documentation: `docs(quality): record S4-6D Docker profile evidence`.

### Task 4: Decision handoff

**Files:**
- Modify: `PLAN_ACTIVO.md`
- Modify: `docs/IA_BITACORA.md`
- Modify: `04-requirements/traceability-matrix.md`

- [ ] Record the matrix outcome, test topology and limitations without claiming
  a causal optimisation.
- [ ] Keep NFR-01 `FAIL` unless the controlled 50-user row is strictly below
  300 ms with zero failures.
- [ ] State exactly one evidence-supported optimisation candidate and request
  human approval before implementing it.

## Self-review

- **Spec coverage:** Task 1 confines the exception; Task 2 creates the isolated
  topology; Task 3 creates/cleans the evidence; Task 4 preserves the governance
  boundary before optimisation.
- **Type consistency:** the `docker_internal` boolean is defined by the parser,
  consumed by `run_profile_matrix` and passed to each validation/launch call.
- **Review focus:** fixed-host allowlisting, no public port/volume, module
  invocation and teardown are explicitly owned by Tasks 1–3.
- **Proportion:** this plan adds only a diagnostic Compose path and a guarded
  validation switch; it does not alter business checkout code or deployment.
