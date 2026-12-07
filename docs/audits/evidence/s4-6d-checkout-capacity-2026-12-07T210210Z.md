# Evidencia S4-6D — perfil de capacidad checkout

> **PARCIAL: 3/8 niveles.** Abortada antes de medir 50 usuarios por timeout de 15 s en POST registro-completo durante preparacion de fixtures. No certifica NFR-01. Imagen anterior a los guards finales; las tres filas se revalidaron con el margen final de 28-32 segundos y los conteos de diez histogramas.

- Alcance: carga sintética local; no se usaron datos reales ni se conservaron fixtures.
- Las fases son cotas superiores p95 de histogramas delta, no percentiles exactos.
- NFR-01 se evalúa únicamente en filas de 50 usuarios y exige p95 estrictamente menor a 300 ms.

- Pre-auth mide desde entrada al middleware hasta autenticación: preparación y posibles esperas, no una cola aislada.
- Histogramas de un worker: snapshots filtrados antes/después en archivos .prom; dos workers: N/D por registros independientes.
- Las cotas p95 no se suman ni restan. HTTP usa el resumen final JSON; CSV periódicos se conservan como fuente histórica.
- Locust espera hasta 45 s a tareas pendientes; el resumen exige iniciadas=terminadas=respuestas y cero fallos. Con un worker se cotejan las muestras de todos los histogramas.
- Se exige parada normal y duración activa dentro de solicitada ± min(2 s, 10%); se registran duración solicitada, activa y drenaje (test_stopping → test_stop, excluye HTML).
- Connection acquire incluye espera, ping/apertura y preparación transaccional. SQL mide tiempo DBAPI (driver/red/servidor), se solapa con los lookups ORM y no incluye todo el trabajo de estos.

| workers | usuarios | solicitudes | fallos | RPS | p50 ms | p95 ms | pre-auth p95 ≤ ms | auth p95 ≤ ms | tenancy p95 ≤ ms | init p95 ≤ ms | lock p95 ≤ ms | commit p95 ≤ ms | conexión p95 ≤ ms | usuario p95 ≤ ms | empresa p95 ≤ ms | SQL p95 ≤ ms | solicitada s | activa s | drenaje s | NFR-01 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---|
| 1 | 1 | 123 | 0 | 4.10846844103603 | 41.0 | 94.0 | 10.0 | 25.0 | 10.0 | 10.0 | 25.0 | 25.0 | 5.0 | 10.0 | 10.0 | 10.0 | 30 | 30.075684044999434 | 0.002618163000079221 | N/A |
| 1 | 10 | 227 | 0 | 7.4899738693798135 | 620.0 | 2800.0 | 1000.0 | 1000.0 | 250.0 | 250.0 | 300.0 | 1000.0 | 500.0 | 300.0 | 250.0 | 500.0 | 30 | 30.281937268000547 | 0.04426731499916059 | N/A |
| 1 | 25 | 476 | 0 | 15.172880843268878 | 720.0 | 5100.0 | 2500.0 | 1000.0 | 250.0 | 250.0 | 250.0 | 500.0 | 1000.0 | 250.0 | 250.0 | 250.0 | 30 | 30.37200070200015 | 1.0411989509993873 | N/A |
