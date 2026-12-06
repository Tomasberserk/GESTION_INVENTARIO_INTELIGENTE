# Diseño — Diagnóstico NFR-01 con checkout puro

## Intención

Determinar con evidencia reproducible por qué el checkout POS alcanzó p95 de
`1,000 ms` en la corrida S4-6B, sin cambiar la meta NFR-01 (`<300 ms`), las
reglas de negocio, el aislamiento de tenancy ni los locks de inventario.

La corrida anterior mezcló el periodo medido con 50 registros de empresa y
150 creaciones de producto. Esas operaciones usan hashing bcrypt, validaciones
y escritura en PostgreSQL, por lo que no permiten atribuir el p95 de checkout
a una fase concreta. Aunque la fila de ventas tuvo su propio p95, seguía
compitiendo contra dicho aprovisionamiento y contra dashboard/reportes.

## Objetivos

- Ejecutar un benchmark de **solo checkout** con 50 usuarios virtuales durante
  60 segundos, sobre PostgreSQL y API temporales locales.
- Aprovisionar previamente cuentas, tokens, empresas y productos sintéticos;
  los tokens y contraseñas vivirán únicamente en un archivo temporal ignorado
  fuera del repositorio.
- Exponer histogramas Prometheus de duración por fases de checkout, con un
  conjunto fijo de labels: `tenancy`, `sale_initialize`, `stock_lock` y
  `commit`.
- Registrar p95 HTTP de checkout, p95 por fase, conteo de ventas y errores en
  CSV/HTML/Markdown fechados. Declarar `PASS` o `FAIL` sin alterar NFR-01.

## No objetivos

- No cambiar el umbral `<300 ms`, borrar datos reales, llamar servicios
  remotos, leer `.env`, ni registrar PII, tokens, UUIDs, correos o cuerpos.
- No eliminar `SELECT ... FOR UPDATE`, snapshots, validación de tenancy ni
  las garantías ACID para intentar reducir latencia.
- No asumir una optimización antes de que el perfil identifique la fase lenta.

## Alternativas consideradas

1. **Diagnóstico + benchmark puro — seleccionada por el equipo.** Separa
   setup de medición y hace visible la fase responsable. Requiere una
   iteración adicional, pero permite una decisión técnica defendible.
2. Ajustar solo Locust. Aclara el p95 de ruta, pero no separa validación,
   lock y commit; no explica qué cambiar si sigue fallando.
3. Optimizar consultas o índices de inmediato. Se descarta por ser una
   intervención prematura con riesgo de degradar concurrencia/tenancy.

## Diseño técnico

1. Un runner local seguro valida host y base de prueba como en S4-6B. Antes
   de iniciar Locust, crea 50 fixtures sintéticos mediante HTTP, obtiene los
   tokens retornados y los escribe en un fichero temporal. El setup no forma
   parte de las estadísticas de Locust.
2. Un locustfile específico de checkout lee esas fixtures temporales. Cada
   usuario ejecuta exclusivamente `POST /api/v1/ventas/{empresa_id}` contra
   un producto de stock suficientemente alto. Sus nombres de ruta son
   templated, sin UUIDs.
3. `execute_checkout()` registra cuatro duraciones de fase en un histograma
   Prometheus separado. Las etiquetas son constantes y no contienen datos de
   negocio: `tenancy`, `sale_initialize`, `stock_lock`, `commit`.
4. El runner consulta `/metrics` al final, calcula percentiles con buckets
   Prometheus y genera una evidencia Markdown que vincula la fuente CSV/HTML
   de Locust y los buckets de fases. Después elimina sus fixtures temporales
   y detiene solo su API/PostgreSQL temporales.

## Criterios de salida

- Pruebas RED→GREEN para labels permitidos, ausencia de PII y el escenario
  checkout-only; Ruff, import-linter y suite relevante verdes.
- Evidencia fechada reproducible con 50 usuarios, 60 s, p95 de checkout,
  errores, fases y estado exacto frente a `<300 ms`.
- Si el p95 sigue por encima de la meta, se documenta `FAIL` y se formula
  una hipótesis única de optimización basada en la fase dominante; no se
  modifica producción en este diseño.

## Decisiones del equipo

- El usuario eligió la alternativa 1 el 2026-12-02.
- La IA asistió en el análisis y redacción; aprobación e interpretación final
  corresponden al equipo humano.
