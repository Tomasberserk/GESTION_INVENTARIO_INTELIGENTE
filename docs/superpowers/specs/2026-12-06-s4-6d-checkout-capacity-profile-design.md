# Diseño — S4-6D: perfil de capacidad del checkout

## Intención

Explicar con evidencia reproducible por qué el checkout POS no cumple NFR-01
(`p95 <300 ms` con 50 usuarios) antes de cambiar su código de negocio o su
topología. La medición S4-6C fue válida y obtuvo `p95=3,600 ms`, cero fallos y
fases internas que no explican todo el tiempo HTTP; no autoriza atribuir una
causa ni relajar el requisito.

## Objetivos

- Medir checkout sintético aislado con 1, 10, 25 y 50 usuarios, cada nivel en
  una corrida separada, y conservar p50/p95, solicitudes, fallos y RPS.
- Capturar deltas de histogramas entre inicio y fin de cada corrida para las
  fases existentes y una medición fija de autenticación del checkout cuando
  hay un solo worker.
- Comparar exactamente la misma matriz con 1 y 2 workers de Uvicorn sobre
  PostgreSQL local de prueba, sin modificar Render ni producción.
- Producir una tabla de evidencia que permita decidir una única optimización
  posterior basada en datos.

## No objetivos

- No cambiar NFR-01, `SELECT ... FOR UPDATE`, validación de tenancy,
  snapshots, atomicidad, esquema ni índices durante este diagnóstico.
- No usar `.env`, hosts/remotos, datos reales, PII, tokens persistentes ni
  desplegar a Render/Vercel.
- No declarar una causa raíz cuando el perfil sea inconcluso, ni promover la
  rama automáticamente.

## Diseño técnico seleccionado

1. Se conserva `scripts/run_s4_6_locust.py` como benchmark canónico: solo
   acepta 50 usuarios y 60 segundos para NFR-01.
2. Un runner nuevo, local y protegido, inicia únicamente procesos Uvicorn que
   creó él mismo, con `--workers 1` y `--workers 2`, y los detiene en `finally`.
   Reutiliza PostgreSQL con nombre de prueba validado y crea fixtures sintéticas
   fuera de cada reloj de Locust.
3. Con un solo worker, el runner toma un snapshot de `/metrics` después del
   aprovisionamiento y otro al finalizar cada nivel. Calcula cotas p95 a partir
   de deltas, no de los contadores acumulados. Con dos workers, el p95 HTTP de
   Locust sigue siendo válido, pero las fases y autenticación se registran como
   `N/D`: cada worker posee un registro Prometheus en memoria independiente y
   una única consulta no los agrega honestamente. Las labels continúan finitas
   y libres de PII.
4. La dependencia de autenticación observa únicamente solicitudes `POST` a la
   ruta canónica de venta en un histograma sin labels dinámicas. Las cuatro
   fases actuales no cambian; la nueva señal separa autenticación de la parte
   transaccional ya medida.
5. Un resumen Markdown/CSV fechado guarda matriz `workers × usuarios`, p50,
   p95, RPS, fallos y cotas de fases. El informe describe observaciones, no
   infiere un arreglo automático.

## Alternativas consideradas

1. **Perfil por capacidad y workers — seleccionada.** Distingue cola/capacidad
   de tiempo dentro de aplicación, manteniendo la semántica transaccional.
2. Subir de inmediato a dos workers. Se descarta: puede ocultar el cuello y
   no demuestra que funcione con el límite de recursos real.
3. Quitar locks o cachear stock. Se descarta: reduciría garantías ACID y no
   corrige la causa demostrada.

## Criterios de salida

- RED→GREEN para validaciones locales, niveles `1,10,25,50`, workers `1,2`,
  snapshots delta para un worker, marca `N/D` verificable para fases de dos
  workers y ausencia de PII/labels dinámicas.
- Evidencia fechada y reproducible; cada corrida conserva `FAIL` si p95 no es
  estrictamente menor que 300 ms.
- Se presenta al equipo una recomendación única: cambio de workers, ajuste de
  pool/consulta/índice o perfil adicional. La implementación de esa
  optimización requiere aprobación humana separada.

## Decisión humana

El equipo aprobó este diseño el 2026-12-06. La IA asistió en análisis y
redacción; la interpretación del perfil y cualquier cambio de rendimiento
posterior pertenecen al equipo humano.
