# 00 — Git Conventions

## Branch strategy

```
main                    Production. Deploys to live environment upon release tag.
  |-- dev               Integration branch. Merges from tested feature branches.
        |-- feat/<module>-<hu>    Feature branch for a specific user story
        |-- fix/<module>-<issue>  Bug fix branch
        |-- chore/<description>   Infrastructure, linter, dependencies, or docs
        |-- hotfix/<description>  Urgent patch branched directly from main
```

- **Flujo vigente:** `feature → dev → main`. Toda tarea inicia en una rama `feat/`, `fix/`, `chore/` o `codex/`; pasa a `dev` solo tras revisión independiente y CI verde; `main` recibe únicamente una promoción auditada desde `dev`.
- La protección remota de ramas debe configurarse en GitHub antes del primer despliegue. Mientras tanto, el equipo aplica esta regla manualmente y registra cada promoción en el PR, el log de CI y `PLAN_ACTIVO.md`.
- One branch represents exactly one task or story and is deleted immediately after merge.

## Branch naming

`[type]/[module]-[short-description]` — example: `feat/inventario-barcode-scanner`

## Commit format (Conventional Commits)

Format: `type(scope): imperative, lowercase, no trailing period`

| Type | When to use | Example |
|---|---|---|
| `feat` | New functionality | `feat(pos_ventas): add pessimistic row locking on checkout` |
| `fix` | Bug fix | `fix(inventario): prevent negative stock on fractional bulk items` |
| `docs` | Documentation updates | `docs(06-data): update data model and remove legacy tables` |
| `refactor` | Restructuring without changing behavior | `refactor(auth_tenancy): extract facade from auth service` |
| `test` | Add or update automated tests | `test(pos_ventas): add concurrency test with 10 threads` |
| `chore` | CI/CD, dependencies, linter | `chore(importlinter): add contracts for 6 modular domains` |

## Pull request & merge policy

- **Squash and merge** for feature branches merging into `dev` (preserves clean history).
- **Green CI required:** GitHub Actions `build`, `boundary-check`, and `test` must pass.
- **Docs updated:** Pull request must include doc changes if behavior changed.
- **Promotion to `main`:** requires the prior merge into `dev`, a fresh green CI run, and an auditor distinct from the implementer.

---

**Related:** [`./agile-conventions.md`](./agile-conventions.md) · [`./definition-of-done.md`](./definition-of-done.md)
