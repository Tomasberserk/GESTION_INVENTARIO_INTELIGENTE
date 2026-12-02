# Diseño S4-6 — Cierre MVP y paquete de sustentación gobernado

**Estado:** aprobado por el equipo humano el 2026-12-02.
**Propósito:** cerrar el MVP con evidencia reproducible, honesta y ubicada en la sección SDD que le corresponde; no añadir funcionalidades de producto.

## Intención y criterio de éxito

La evaluación debe poder recorrer: requisito o criterio de gobernanza → comando o recorrido → resultado fechado → commit, artefacto o captura. Un control sin evidencia queda `PARTIAL` o `NO VERIFICADO`; nunca se convierte en `PASS` por redacción.

La salida de S4-6 es un paquete de sustentación que diferencia el MVP de trabajo futuro: Flutter/offline-first, factory y despliegue real.

## Alcance

### Incluido

1. Reconciliar documentación viva con el código y CI certificada `#46940115549` (`20360ed`): calidad, cobertura, Docker, arquitectura modular, métricas y CI/CD.
2. Actualizar documentos propietarios que estén desfasados, no duplicarlos: `00-sdd-guide.md`, `07-api/README.md`, `04-requirements/`, `11-quality/`, `13-operations/` y `docs/audits/MATRIZ_EVIDENCIA_GOBERNANZA.md`.
3. Comparar `07-api/contracts/openapi/openapi-spec.yaml` con `app.openapi()` por rutas, métodos, códigos y respuestas. El YAML nunca se sobrescribe automáticamente.
4. Registrar evidencia fechada: Locust para NFR-01, y STT/voz para NFR-06 solo si el proveedor ya configurado funciona sin revelar secretos.
5. Capturar el recorrido tendero sintético en escritorio y móvil autenticado.
6. Consolidar resultados en `docs/audits/`, incluido informe HTML y la bitácora de IA.
7. Archivar Sprint 4 según `AGENTS.md` solo tras tener evidencia completa.
8. Formalizar desde ahora el flujo `feature → dev → main`, sin reescribir el historial ya publicado en `main`.

### Excluido

- Flutter/offline-first, activar ADR-005, factory o nuevas funcionalidades.
- Crear secretos, dominios, servicios, despliegues o tags de producción.
- Leer/publicar `.env`, tokens, claves o datos reales.
- Eliminar documentos, muestras o archivos históricos antes de una clasificación y aprobación explícita.

## Decisiones de diseño

| Tema | Decisión | Motivo |
|---|---|---|
| Fuente de verdad | Código, comandos reproducibles y CI `#46940115549`; no informes históricos | Evita cifras contradictorias. |
| Estados | `PASS`, `PARTIAL`, `FAIL`, `NO VERIFICADO` | Taxonomía de la matriz de evidencia. |
| NFR-06 | p95 `<5 s` con red y proveedor | Decisión humana; registrar resultado real. |
| ADR | Aceptados: ADR-001..004 y ADR-006; ADR-005 fuera del MVP | No presentar propuesta no integrada como aceptada. |
| Migraciones | Estado `001`..`015`, con reversibilidad existente | Debe reflejar el repositorio real. |
| Locust | Solo PostgreSQL y datos sintéticos locales | Prohíbe carga contra tiendas reales. |
| STT | Audio sintético y proveedor configurado | Usa cuota existente sin exponer secretos. |
| Documentación | Corregir el documento canónico; conservar histórico con aviso de vigencia; crear solo si no existe destino SDD | Evita redundancia y pérdida de trazabilidad. |
| Git | Feature parte de `dev`; revisión + CI verde integran en `dev`; promoción auditada de `dev` llega a `main` | Protege la rama de entrega. |

## Ubicación gobernada

| Evidencia | Ubicación canónica |
|---|---|
| Estado SDD y Gate 4 | `00-sdd-guide.md` |
| HU/BR/NFR | `04-requirements/traceability-matrix.md` y `non-functional.md` |
| Contrato HTTP | `07-api/README.md` y `07-api/contracts/openapi/` |
| Pruebas, Locust y demo | `11-quality/` y `docs/audits/` |
| Métricas y STT | `13-operations/observability.md` |
| CI/CD y Docker | `10-devops/` |
| Flujo de ramas | `00-governance/git-conventions.md` y `AGENTS.md` |
| Informe de sustentación | `docs/audits/INFORME_CIERRE_MVP_2026-12-02.html` |
| IA | `docs/IA_BITACORA.md` |
| Trabajo vivo/cerrado | `PLAN_ACTIVO.md` y luego `docs/audits/planes-cerrados/` |

## Criterios de salida

- Cifras de cobertura, migraciones, ADR, routers, health, Docker y CI coinciden con código o Run `#46940115549`.
- El contraste OpenAPI es reproducible y sus diferencias se resuelven o se declaran.
- Locust/STT tienen entorno, fecha y métrica real o quedan `NO VERIFICADO`.
- Demo con datos sintéticos y viewport móvil autenticado.
- Informe HTML enlaza evidencia primaria y no sustituye bitácora IA.
- Las compuertas pasan antes del cierre y no se incluyen archivos fuera de alcance.

## Riesgos y dependencias humanas

- Locust, demo y STT requieren PostgreSQL, backend y frontend locales; STT además proveedor preconfigurado.
- Las capturas humanas no se declaran hechas si no existen.
- La limpieza solo elimina candidatos aprobados y con referencias reemplazadas.
- El despliegue real sigue diferido hasta configurar Render, Vercel, dominios y GitHub Environment `production`.
