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

1. Se conserva `scripts/run_s4_6_locust.py` como benchmark canónico: exige
   50 usuarios y usa 60 segundos por defecto para NFR-01; su CLI permite
   modificar la duración y esta debe registrarse en la evidencia.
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

1. **Perfil por capacidad y workers — seleccionada.** Permite observar cómo
   cambian HTTP y fases internas con la carga; no separa por sí solo cola,
   consultas y capacidad del host. Mantiene la semántica transaccional.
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

## Enmienda de observación S4-6D/F — 2026-12-07

El usuario aprobó completar la observación antes de seleccionar una
optimización. La primera matriz Docker dejó auth sin muestras incluso con un
worker. La reproducción HTTP mostró que el router incluido expone la plantilla
`/ventas/{empresa_id}`; el selector original solo admitía la plantilla con
`/api/v1`. Se corrige la selección usando el path exclusivamente en memoria
para excluir alias, sin modificar autorización ni respuestas.

Además, `checkout_pre_auth_duration_seconds` mide desde entrada al middleware
hasta inicio de la dependencia de autenticación mediante reloj monotónico en
el scope ASGI. Incluye preparación y posibles esperas; no equivale a espera de
pool, cola de hilos ni SQL individual. Las cuatro fases existentes permanecen
intactas. Peticiones rechazadas antes de entrar a esa dependencia no se miden
en auth/pre-auth.

El runner guarda snapshots `.prom` reconstruidos con histogramas permitidos y
labels finitas. Agrega `pre_auth_p95_bound_ms` a la tabla y mantiene `N/D` para
tiempos internos con dos workers. Las cotas p95 no se suman ni restan; el CSV
periódico y el HTML final de Locust se distinguen como fuentes. Se conserva el
benchmark canónico de 60 s y su estado hasta una nueva ejecución válida.

La captura al terminar Locust no espera a drenar peticiones y no es atómica
entre familias de histogramas. Los deltas pueden contar solicitudes que aún
no tienen respuesta registrada por Locust. Se revisan conteos junto a cotas y
no se interpreta una diferencia de p95 como tiempo exacto de otra fase.

Verificación: solicitudes HTTP reales (venta, JWT inválido y exclusión de
GET/alias), deltas reproducibles sin PII, matriz Docker completa y regresión
Linux con PostgreSQL y cobertura global/POS 80/90. Este alcance no autoriza
cambiar pool, locks, consultas, índices ni workers de producción.
