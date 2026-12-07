# Evidencia S4-6D/G — intento interrumpido 211212Z

**Estado: PARCIAL / NO COMPARABLE como matriz de 30 s.** No certifica NFR-01.

| Workers | Usuarios | Iniciadas/terminadas/respuestas | Fallos HTTP | p95 HTTP | Activa | Drenaje | Calificación |
|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 1 | 89/89/89 | 0 | 610 ms | 31,913 s | 0,106 s | Ventana dentro de tolerancia; variabilidad frente a 210210Z |
| 1 | 10 | 10/10/10 | 0 | 68.000 ms | 56,709 s (ver JSON exacto) | 11,453 s (ver JSON exacto) | Rechazada: activa fuera de 30 ± 2 s |

Las fuentes exactas son los archivos `-final.json`, CSV/HTML y snapshots
`-metrics-before/after.prom` del mismo prefijo. El nivel siguiente quedó
interrumpido; sus archivos parciales no constituyen una medición certificada.
Se detuvo únicamente el contenedor propio al observar la ventana no comparable
(`exit 137` por detención explícita, no diagnóstico de OOM). El `finally` retiró
ambos contenedores y la red del proyecto `gestion_s4_6d`.

La imagen incorpora el reloj monotónico, drenaje, validación de entrada y
watchdog. Después de esta evidencia se endureció el validador para rechazar
ventanas tanto demasiado cortas como demasiado largas (±min(2 s, 10%)).
No se rebajó la meta de latencia ni se modificó el pool, SQL, locks o índices.
El host compartido (2 CPU/1,86 GiB y seis contenedores ajenos) no permite atribuir
la pausa a una causa exclusiva. Se preserva la evidencia previa y no se repite
carga indefinidamente. Queda pendiente repetir la matriz con recursos estables.
