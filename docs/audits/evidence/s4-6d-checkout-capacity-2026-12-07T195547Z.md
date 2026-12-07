# Evidencia S4-6D — perfil de capacidad checkout

- Alcance: carga sintética local; no se usaron datos reales ni se conservaron fixtures.
- Las fases son cotas superiores p95 de histogramas delta, no percentiles exactos.
- NFR-01 se evalúa únicamente en filas de 50 usuarios y exige p95 estrictamente menor a 300 ms.

- Pre-auth mide desde entrada al middleware hasta autenticación: preparación y posibles esperas, no una cola aislada.
- Histogramas de un worker: snapshots filtrados antes/después en archivos .prom; dos workers: N/D por registros independientes.
- Las cotas p95 no se suman ni restan. HTTP proviene del CSV periódico de Locust; el HTML de cierre puede diferir.

- Ejecución: 2026-12-07 19:55–20:01 UTC; 30 s configurados por nivel (incluye rampa), sobre PostgreSQL 16.15 efímero en tmpfs y Python 3.12.16. Docker Linux: 2 CPU, 1.997.266.944 bytes de memoria total (1,86 GiB), compartidos con otros seis contenedores al iniciar. No hubo medición continua de CPU/RAM; no se atribuye causalidad al host.
- Estado: las 8 corridas terminaron en exit 0; 0 fallos HTTP reportados. Se retiraron los dos contenedores diagnósticos y su red; no quedan fixtures. La matriz es complementaria y no sustituye el benchmark canónico de 60 s ni certifica Render. NFR-01 sigue `FAIL`.

| workers | usuarios | solicitudes | fallos | RPS | p50 ms | p95 ms | pre-auth p95 ≤ ms | auth p95 ≤ ms | tenancy p95 ≤ ms | init p95 ≤ ms | lock p95 ≤ ms | commit p95 ≤ ms | NFR-01 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|:---|
| 1 | 1 | 122 | 0 | 4.236394839829315 | 25.0 | 65.0 | 10.0 | 25.0 | 5.0 | 10.0 | 10.0 | 25.0 | N/A |
| 1 | 10 | 575 | 0 | 19.451763212379728 | 250.0 | 790.0 | 250.0 | 250.0 | 50.0 | 50.0 | 50.0 | 250.0 | N/A |
| 1 | 25 | 996 | 0 | 33.75440802472434 | 410.0 | 1100.0 | 500.0 | 300.0 | 100.0 | 100.0 | 100.0 | 250.0 | N/A |
| 1 | 50 | 1123 | 0 | 38.51560932215103 | 900.0 | 2000.0 | 500.0 | 2500.0 | 50.0 | 100.0 | 100.0 | 250.0 | FAIL |
| 2 | 1 | 118 | 0 | 4.105908930510198 | 22.0 | 120.0 | N/D | N/D | N/D | N/D | N/D | N/D | N/A |
| 2 | 10 | 926 | 0 | 31.817424381540636 | 56.0 | 390.0 | N/D | N/D | N/D | N/D | N/D | N/D | N/A |
| 2 | 25 | 825 | 0 | 27.879672479709573 | 360.0 | 2200.0 | N/D | N/D | N/D | N/D | N/D | N/D | N/A |
| 2 | 50 | 802 | 0 | 27.255648172854954 | 1200.0 | 3300.0 | N/D | N/D | N/D | N/D | N/D | N/D | FAIL |

## Contraste de fuentes y muestras

Los CSV son periódicos. Los HTML representan el cierre de Locust; sus valores
se conservan separados y no se reemplaza ningún dato crudo:

| Workers / usuarios | Solicitudes CSV | Solicitudes HTML | p95 CSV ms | p95 HTML ms |
|---|---:|---:|---:|---:|
| 1 / 1 | 122 | 123 | 65 | 71 |
| 1 / 10 | 575 | 577 | 790 | 790 |
| 1 / 25 | 996 | 1005 | 1100 | 1100 |
| 1 / 50 | 1123 | 1151 | 2000 | 2000 |
| 2 / 1 | 118 | 118 | 120 | 120 |
| 2 / 10 | 926 | 944 | 390 | 380 |
| 2 / 25 | 825 | 844 | 2200 | 2200 |
| 2 / 50 | 802 | 829 | 3300 | 3300 |

Se recalcularon las 24 cotas internas desde los 8 snapshots `.prom` y todas
coinciden con la matriz. Conteos delta del bucket `+Inf`:

| Usuarios (1 worker) | Pre-auth | Auth | Cada fase de venta |
|---|---:|---:|---:|
| 1 | 123 | 123 | 123 |
| 10 | 579 | 579 | 579 |
| 25 | 1018 | 1018 | 1018 |
| 50 | 1188 | 1183 | 1182 |

El runner no drena solicitudes al detener Locust. La captura no es atómica
entre familias; puede haber solicitudes aún en curso o terminadas por el
servidor sin respuesta contabilizada por el cliente. Por ello las poblaciones
HTTP/pre-auth/auth/fases no son exactamente las mismas. Los contadores distintos
no demuestran ventas perdidas ni fallos de integridad; tampoco permiten
certificar que cada intento recibió una respuesta final.

## Lectura y siguiente diagnóstico

Con 1 worker/50 usuarios, pre-auth tiene cota p95 de 500 ms y auth de 2500 ms;
tenancy 50 ms, inicialización/bloqueo 100 ms y commit 250 ms. Esto orienta a
examinar la dependencia de autenticación, que incluye consultas y sus esperas;
no demuestra que la validación criptográfica del JWT sea lenta ni identifica
pool, SQL o cola como causa exclusiva. Con dos workers se observó mayor p95 HTTP
en este entorno compartido; no se recomienda cambiar producción a dos workers
basándose en esta corrida.

Siguiente candidato único: descomponer la adquisición de conexión y las consultas
dentro de autenticación con una ventana de medición que espere solicitudes
pendientes y recursos controlados. Antes de optimizar, contrastar esas señales;
después del cambio elegido, repetir el benchmark canónico de 50 usuarios/60 s.
S4-6D y el MVP permanecen abiertos.

Los HTML solo recibieron limpieza de cuatro espacios en una línea vacía para
cumplir higiene Git; JSON embebido y resultados permanecen intactos. El escaneo
de artefactos no encontró JWT, bearer tokens ni credenciales del perfil.
