# Evidencia S4-6D — perfil de capacidad checkout

- Alcance: carga sintética local; no se usaron datos reales ni se conservaron fixtures.
- Las fases son cotas superiores p95 de histogramas delta, no percentiles exactos.
- NFR-01 se evalúa únicamente en filas de 50 usuarios y exige p95 estrictamente menor a 300 ms.
- Topología: API y Locust en un mismo contenedor Linux/Python 3.12, PostgreSQL 16 efímero en otro contenedor de la red `gestion_s4_6d_default`; sin puertos publicados. Ejecución secuencial, `--run-time 30s` por nivel y rampa de hasta 10 usuarios/s incluida en la ventana.
- Fuente de esta tabla: último snapshot de cada `*_stats.csv`. Locust escribe CSV periódicamente; el HTML de cierre puede incluir solicitudes adicionales. En 1 worker/50 usuarios hay 1.551 en CSV y 1.554 en HTML; ambos muestran p95 de 1.400 ms. En 2 workers/50 usuarios ambos muestran 446 y p95 de 2.100 ms. Se preservan todos los archivos originales.
- Los percentiles HTTP de Locust son aproximados. En 2 workers/1 usuario el CSV registra p95 de 41 ms y el HTML final 38 ms; no se mezclan fuentes dentro de la tabla.
- Limitación pendiente: `auth` quedó `N/D` también con 1 worker, sin medición utilizable para explicar la latencia. Con 2 workers, auth/fases son `N/D` por diseño al no agregar registros Prometheus entre procesos. No se conservaron los snapshots de métricas, por lo que las cotas de fases no pueden recalcularse desde los artefactos crudos.
- Limitación temporal: se configuraron 30 s por nivel, pero el HTML de 2 workers/50 usuarios refleja actividad entre 18:24:32 y 18:24:46 UTC. No equivale a una ventana estable de 30 s a plena carga. El historial muestra pausas de 11 s en sus últimas muestras. No se recogieron CPU/RAM ni repeticiones para atribuir esa variación.
- Uso: diagnóstico local complementario. No sustituye la corrida canónica de 60 s ni certifica capacidad en Render. NFR-01 permanece `FAIL`; S4-6 y el MVP siguen abiertos.

| workers | usuarios | solicitudes | fallos | RPS | p50 ms | p95 ms | auth p95 ≤ ms | tenancy p95 ≤ ms | init p95 ≤ ms | lock p95 ≤ ms | commit p95 ≤ ms | NFR-01 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---|
| 1 | 1 | 115 | 0 | 4.044694309778052 | 30.0 | 83.0 | N/D | 10.0 | 10.0 | 25.0 | 25.0 | N/A |
| 1 | 10 | 824 | 0 | 28.53437050152193 | 82.0 | 440.0 | N/D | 25.0 | 50.0 | 50.0 | 100.0 | N/A |
| 1 | 25 | 1148 | 0 | 38.604405884676865 | 380.0 | 920.0 | N/D | 50.0 | 100.0 | 50.0 | 250.0 | N/A |
| 1 | 50 | 1551 | 0 | 52.57642925740649 | 590.0 | 1400.0 | N/D | 50.0 | 50.0 | 50.0 | 100.0 | FAIL |
| 2 | 1 | 140 | 0 | 4.8039459466154675 | 16.0 | 41.0 | N/D | N/D | N/D | N/D | N/D | N/A |
| 2 | 10 | 1057 | 0 | 35.57758271210636 | 48.0 | 250.0 | N/D | N/D | N/D | N/D | N/D | N/A |
| 2 | 25 | 752 | 0 | 25.470892537981115 | 600.0 | 1900.0 | N/D | N/D | N/D | N/D | N/D | N/A |
| 2 | 50 | 446 | 0 | 32.07788329204491 | 690.0 | 2100.0 | N/D | N/D | N/D | N/D | N/D | FAIL |
