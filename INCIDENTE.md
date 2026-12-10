# Análisis de incidente — Guía consolidada 912-40011873 (6 de mayo de 2026)

## 1. Resumen

El 6 de mayo de 2026, en plena temporada del Día de la Madre, la guía consolidada `912-40011873` (vuelo AS812, cupo de 9.500 kg cobrables, cinco fincas) cerró en la v1 con **968 cajas** y **9.497,5 kg cobrables**. La aerolínea recibió **874 cajas** (8.577,5 kg cobrables) y **31 cajas** se quedaron en el cuarto frío porque la guía figuraba llena.

Las cuentas físicas cuadran sin ninguna caja perdida:

| Concepto | Cajas | Fuente |
|---|---|---|
| Recibidas por la aerolínea | 874 | `05-06 21:12:44 aerolinea RECIBO` |
| Retenidas en el cuarto frío por «guía llena» | 31 | `05-07 07:30:00 bodega INVENTARIO` |
| **Total físico** | **905** | Igual a `cajas_pedidas=905` del reclamo (`05-07 09:15:00 comercial`) |
| Registradas y facturadas por la v1 | 968 | `05-06 18:40:00 api corte` |
| **Registros sin caja física (duplicados)** | **94** | 968 − 874 |

Los 94 registros duplicados sumaron 920 kg cobrables que no existían (9.497,5 − 8.577,5). Con ellos la guía llegó al cupo y la API rechazó con `409 CUPO_EXCEDIDO` cajas reales (`05-06 18:31:40`, `cobrable_con_caja_kg=9506.5`), mientras en el avión quedaban 922,5 kg libres (9.500 − 8.577,5).

## 2. Hipótesis y evidencia

| # | Hipótesis (quién la propone) | Veredicto | Evidencia en los registros de 4.1 |
|---|---|---|---|
| H1 | Los operarios temporales registraron cajas dos veces (jefe del cuarto frío). | **Descartada como causa raíz.** | La etiqueta `ET-0506-04102` se registró 4 veces (`cajas_guia` 611, 612, 613 y 614). Tres de esos envíos los hizo la tableta sola: la petición original y dos reintentos con `accion_usuario=no` (`17:05:41.882` y `17:05:49.884`). El único envío humano (`17:06:11.430`, `accion_usuario=si`) llegó después de que la pantalla mostrara «No se pudo registrar la caja. Intente de nuevo.» (`17:05:57.886`), cuando la API ya había guardado la caja 3 veces. El operario siguió una instrucción falsa del sistema. Lo mismo ocurre en CF-05 (`17:48:12.007`, `ET-0506-04388`, `accion_usuario=no`). |
| H2 | El Wi-Fi del cuarto frío (infraestructura). | **Descartada.** | La única caída registrada es a las `07:12:05` (AP-CF-2, 14 s), casi diez horas antes. Durante los duplicados de CF-03 la señal era estable: `16:58:30` y `17:06:30` con rssi de −57 y −56 dBm y `desconexiones_ultima_hora=0`. Además, todas las peticiones llegaron y se confirmaron: `errores_5xx=0` y cada intento tiene su `201` en el servidor. La prueba definitiva: a las `17:52:30`, la misma tableta CF-03 registró en la guía pequeña `912-40011890` (58 cajas) en **95 ms**. Misma red y misma tableta; lo único distinto es el tamaño de la guía. |
| H3 | La báscula de la aerolínea (comercial). | **Descartada.** | La discrepancia es de **número de cajas**, no de peso: 874 recibidas más 31 en bodega son exactamente las 905 pedidas. La aerolínea cobró sobre las cajas que recibió; la diferencia de 920 kg cobrables es la de los 94 registros sin caja física. |
| H4 | Subir a 30 s la espera de las tabletas (desarrollo, propuesta de solución). | **Descartada: oculta el síntoma.** | La duración del POST crece con el tamaño de la guía: 48 cajas → 92 ms; 155 → 1.310 ms; 371 → 4.210 ms; 502 → 6.880 ms; 611 → 8.408 ms; 747 → 9.604 ms; 968 → 11.240 ms (`max_post=13120 ms`). Con 950 cajas y 6 tabletas en cola, 30 s mantendría a los operarios más de 10 s por caja (el requisito es p95 ≤ 300 ms) y no evita duplicados: un reintento manual o un corte real de Wi-Fi seguirían insertando otra vez la misma etiqueta, porque la API no es idempotente. |

## 3. Causa raíz y capa

**Causa raíz: el servidor.** La API v1 tenía dos defectos que el incidente combinó:

1. **No era idempotente.** No existía una restricción de unicidad sobre la etiqueta ni una verificación de reintentos: cada POST con la misma etiqueta insertaba otra caja y respondía `201`. Este es el defecto que produjo los 94 registros fantasma.
2. **Su costo crecía con la guía, dentro del bloqueo.** Para cada caja, la v1 bloquea la guía, lee todas sus cajas y recalcula el peso cobrable en la aplicación: O(n) mientras las otras 5 tabletas esperan. Con más de 600 cajas el POST pasó de 8 s (`17:05:42`, `dur=8408ms`, `cajas_guia=611`; `p95_post=9310ms` a las 17:30 con 6 tabletas activas).

**Desencadenante: el cliente.** El 21 de abril se desplegó el cliente 2.3.0 con espera de 8.000 ms y 2 reintentos automáticos, probado solo con guías de 30 a 80 cajas (`pruebas=guias_de_30_a_80_cajas`), donde el POST tarda unos 90 ms. El 6 de mayo, con la guía por encima de 600 cajas, cada POST superaba los 8 s. La tableta abandonaba la espera justo antes de recibir el `201` y reintentaba a ciegas; tras dos reintentos mostraba un error falso que provocaba un cuarto envío manual.

**Por qué es el servidor y no el cliente:** reintentar ante una espera vencida es un comportamiento normal y esperable de cualquier cliente en una red inestable, como lo es este cuarto frío. Un servidor que factura por registro debe tolerarlo. Corregir solo el cliente (quitar los reintentos o subir la espera) deja la puerta abierta a duplicados por cualquier otro camino: un doble toque, una recarga o un corte real de red.

**Falla de proceso asociada:** la versión 2.3.0 no se probó con guías consolidadas (600 a 950 cajas, 6 tabletas simultáneas), justo el escenario de temporada descrito en la operación.

## 4. Cómo este corte evita que se repita

| Factor del incidente en la v1 | Control en este corte | Dónde se ve |
|---|---|---|
| Reintentos con la misma etiqueta insertaban otra caja. | Restricción `UNIQUE(etiqueta)` en la base. Un reintento con los mismos datos y la misma guía responde `201` con la caja ya registrada, sin sumarla otra vez. Con otros datos o en otra guía responde `409 ETIQUETA_DUPLICADA`. Si llegan dos peticiones simultáneas, la restricción las separa dentro de un savepoint. | `models/flores_caja.py` (`_sql_constraints`), `models/flores_guia.py` (`_resolve_global_idempotency`, `_persist_box_safely`); prueba `test_05_idempotencia_y_etiqueta_duplicada` |
| Recalcular leyendo todas las cajas, O(n) dentro del bloqueo. | Totales acumulados en la guía, actualizados en O(1) en la misma transacción que inserta la caja, bajo `SELECT … FOR UPDATE` de la fila de la guía. El Resumen lee las 20 últimas cajas con un índice `(guia_id, registrado_en DESC, id DESC)`. | `models/flores_guia.py` (`_lock_row`, `_create_box_and_update_totals`), `models/flores_caja.py` (`init`) |
| Reintentos automáticos a ciegas y un mensaje de error falso. | Espera de 10 s **sin reintentos automáticos**. Si falla la red, el formulario conserva los datos y el botón pasa a «Reintentar envío»; el reintento es seguro gracias a la idempotencia del servidor. | `static/src/js/cuarto_frio.js` (`fetchWithTimeout`, `submitBoxToApi`); prueba e2e «Corte de Wi-Fi conserva el formulario y el reintento no duplica la caja» |
| Pruebas solo con guías pequeñas. | Pruebas automatizadas de las reglas, los bordes y la idempotencia, y prueba e2e del corte de red en Chromium y Firefox. | `addons/flores_cuarto_frio/tests/`, `e2e/`, `scripts/run_all_tests.sh` |

### Lo que este corte todavía no garantiza

- **Concurrencia y rendimiento con 950 cajas no tienen prueba automatizada.** Se midió a mano: con 6 tabletas registrando 120 cajas en una misma guía, el cupo nunca se superó (80 aceptadas y cobrable exacto de 2.000 kg sobre 2.000), pero el p95 del POST fue de unos 490 ms y hubo picos de unos 11 s.
- **La causa de esos picos es distinta a la de la v1, pero el síntoma se parece.** Odoo trabaja en aislamiento `REPEATABLE READ`: cuando otra tableta confirma primero, PostgreSQL aborta la transacción y Odoo la reintenta con esperas aleatorias. Un pico de 11 s supera la espera de 10 s del cliente, como pasó en mayo con 8 s. **Ahora no genera duplicados**, porque el servidor es idempotente, pero sí obliga al operario a reintentar. La corrección pendiente es registrar en un cursor `READ COMMITTED` para que el bloqueo espere en vez de abortar (ver R-01 en RIESGOS.md y D-04 en DECISIONES.md).
