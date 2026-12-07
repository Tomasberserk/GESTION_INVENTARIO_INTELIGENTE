# Inventario documental S4-6 — Consolidación sin pérdida de trazabilidad

**Corte:** 2026-12-02
**Regla:** este inventario no autoriza borrados. Clasifica qué documento es fuente de
verdad, qué registro es histórico y qué candidato requiere revisión humana antes de
retirarse. La versión anterior permanece recuperable en Git incluso después de una
eliminación aprobada.

## Regla de consolidación

1. Si existe una ubicación SDD propietaria, se corrige ese documento; no se crea un
   resumen paralelo.
2. Los informes con fecha se conservan como `HISTÓRICO`, con una referencia visible a
   la matriz vigente si sus cifras ya fueron superadas.
3. Un `CANDIDATO A RETIRO` requiere comprobar referencias con `rg`, reemplazarlas,
   obtener aprobación humana y retirarlo en un commit separado.
4. Los planes de trabajo no sustituyen la documentación de producto: `PLAN_ACTIVO.md`
   es trabajo vigente; los planes cerrados viven en `docs/audits/planes-cerrados/`.

## Documentos canónicos que se conservan y actualizan

| Familia | Fuente canónica | Propósito |
|---|---|---|
| Gobernanza | `AGENTS.md`, `00-governance/`, `PLAN_ACTIVO.md` | Protocolo IA, DoR/DoD, flujo `feature → dev → main` y trabajo vigente. |
| Diseño SDD | `00-sdd-guide.md`, capítulos `01`–`13` | Arquitectura, dominio, requisitos, calidad y operación. |
| Contrato HTTP | `07-api/README.md` + `07-api/contracts/openapi/openapi-spec.yaml` | Convenciones y contrato versionado; el diff S4-6 evidencia cualquier deriva. |
| Decisiones | `05-architecture/decisions/records/ADR-001..004, ADR-006` | Decisiones aceptadas del MVP. |
| Evidencia vigente | `docs/audits/MATRIZ_EVIDENCIA_GOBERNANZA.md` | Estado consolidado y enlaces a CI/artefactos. |
| Evidencia IA | `docs/IA_BITACORA.md` | Registro cronológico de asistencia IA y validación humana. |
| Demo | `docs/audits/GUIA_DEMO_TENDERO_MVP.md` | Recorrido de sustentación, que se actualiza tras capturas S4-6. |

## Histórico que se conserva

| Familia | Estado | Tratamiento |
|---|---|---|
| `docs/audits/INFORME_AUDITORIA_MVP_2026-11-21.html` | `HISTÓRICO` | Mantener como fotografía de auditoría; la matriz vigente resuelve el estado actual. |
| `docs/INFORME_EVALUACION_ESTRICTO_RUBRICA.html` | `HISTÓRICO` | Mantener advertencia de vigencia; no usar sus porcentajes como certificación actual. |
| `docs/INFORME_PRUEBAS_UNITARIAS_Y_E2E_APA.md` y otros informes fechados | `HISTÓRICO` | Mantener por trazabilidad académica; enlazar la evidencia vigente cuando corresponda. |
| `docs/audits/planes-cerrados/` | `HISTÓRICO GOBERNADO` | Conservar planes cerrados, no reintroducirlos en `PLAN_ACTIVO.md`. |
| `docs/traspaso/` | `HISTÓRICO OPERATIVO` | Mantener como contexto de sesiones, no como especificación vigente. |

## Candidatos a decisión humana posterior al MVP

| Ruta/familia | Clasificación | Motivo | Acción propuesta |
|---|---|---|---|
| `factory/` | `FUERA DE ALCANCE — DESCARTE APROBADO POST-MVP` | El equipo decidió no continuar el modelo de creación de negocios. | Tras cierre MVP: ADR/decisión formal, retirar referencias en `AGENTS.md`, `PLAN_ACTIVO.md` y `docs/VISION_Y_ROADMAP.md`; después evaluar su eliminación en commit independiente. |
| `docs/spec/adr/` | `CANDIDATO A CONSOLIDAR` | Duplica nombres de ADR frente a `05-architecture/decisions/records/`; actualmente es material no integrado. | Comparar contenido y referencias antes de conservar o retirar; no tocar durante S4-6. |
| `PLAN_SOPORTE_CRM.md` y `PLAN_SOPORTE_CRM_TAREAS.md` | `CANDIDATO A ARCHIVAR` | Son planes específicos antiguos, distintos del plan vigente. | Confirmar si su contenido quedó implementado y mover a histórico o retirar con aprobación. |
| `docs/superpowers/plans/` y `docs/superpowers/specs/` | `ARTEFACTO DE EJECUCIÓN` | Sirven para diseño/revisión IA, no para explicar el producto. | Mantener mientras haya trabajo activo; al cerrar cada iniciativa, resumir evidencia canónica y decidir archivo/retención. |
| `ADR-005` Flutter y propuesta Flutter no integrados | `FUERA DE ALCANCE` | Decisión explícita: fase posterior al MVP. | No presentar como ADR aceptado ni incluirlos en este cambio. |

## Verificación antes de cualquier retiro

```powershell
rg -n "<nombre-o-ruta-del-candidato>" .
git status --short
git diff --check
```

Solo tras obtener cero referencias activas o reemplazarlas por la fuente canónica, el
equipo humano puede aprobar la eliminación. Ese cambio se revisa y se integra mediante
`feature → dev → main`, nunca junto a una funcionalidad de producto.
