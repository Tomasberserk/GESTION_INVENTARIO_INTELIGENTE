# Diseño propuesto — S4-6D: perfil Docker-interno

**Estado:** Aprobado por el equipo e implementado; ejecución diagnóstica realizada el 2026-12-07. NFR-01 sigue `FAIL` y la medición de autenticación permanece pendiente.

## Intención

Completar la matriz S4-6D sin depender de puertos publicados en Windows. El
host posee un PostgreSQL nativo en `5432` y Windows impide publicar puertos
adicionales para Docker; ambos factores hacen inválida la ruta host → Docker.

## Enfoque seleccionado

Se añade un archivo Compose exclusivo de diagnóstico,
`docker-compose.s4-6d.yml`, que nunca se usa en despliegue normal:

```text
capacity-profile (runner) ── red privada Docker ── s4_6_postgres
        │
        └── bind mount de solo salida: docs/audits/evidence/
```

- `s4_6_postgres` usa `postgres:16-alpine`, credenciales sintéticas y `tmpfs`;
  no publica `ports`, no reutiliza volúmenes ni datos existentes y desaparece
  al bajar el stack.
- `capacity-profile` se construye con el `Dockerfile` vigente y ejecuta el
  runner ya probado. Uvicorn y Locust siguen comunicándose por `127.0.0.1`,
  pero ambos viven dentro de ese contenedor.
- El runner aceptará el nombre fijo `s4_6_postgres` únicamente cuando la nueva
  opción explícita `--docker-internal` esté presente. Sin dicha opción se
  conserva exactamente la validación actual: solo PostgreSQL local con nombre
  de base de pruebas.
- Solo se monta `docs/audits/evidence/` como salida. Fixtures/JWT temporales,
  la base y los procesos no salen de la red/contendor de diagnóstico.

## Reglas que no cambian

- NFR-01 continúa siendo `p95 < 300 ms` a 50 usuarios; `300 ms` es fallo.
- Se preservan tenancy, `SELECT ... FOR UPDATE`, snapshots y commit atómico.
- La matriz sigue siendo `1/2 workers × 1/10/25/50 usuarios`, con 30 segundos
  por nivel. Con dos workers, auth/fases permanecen `N/D` por los registros
  Prometheus en memoria independientes.
- No hay puertos, `.env`, Render, Vercel, datos reales ni cambios al
  `docker-compose.yml` operativo.

## Alternativas evaluadas

1. **Red Docker privada — seleccionada.** Elimina la colisión y el permiso de
   bind de Windows, conserva un experimento reproducible y no toca servicios
   ajenos.
2. Reparar/desplazar el PostgreSQL nativo de Windows. Descartada: afectaría un
   servicio fuera del alcance del MVP y requiere administración del equipo.
3. Añadir un proxy ad hoc host↔Docker. Descartada: incrementa piezas sin medir
   la aplicación de forma más confiable.

## Criterios de salida

- Pruebas RED→GREEN demuestran que el host Docker interno solo se acepta con
  la opción explícita y que Compose no define puertos ni volúmenes persistentes.
- El stack ejecuta la matriz y produce CSV/Markdown/artefactos Locust sin
  fixtures ni tokens.
- Tras `down`, no quedan contenedores o datos del experimento; la evidencia
  fechada es la única salida persistente.

## Seguimiento

El plan atómico se implementó en la rama feature. La evidencia y sus límites
están en `docs/audits/evidence/s4-6d-checkout-capacity-2026-12-07T181937Z.md`.
La IA asistió en el diagnóstico, implementación y documentación; cualquier
optimización de negocio o cambio de despliegue requiere una decisión posterior
del equipo humano.
