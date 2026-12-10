# Registro de decisiones — DS-FS-20261120-ycki
Inicio: 14:40 · Fin de la Parte 1: 15:20 · Fin: <hora>

## Supuestos
| # | Supuesto | Por qué lo asumí | Qué cambiaría si es falso |
|---|---|---|---|
| S-01 | Todas las horas del enunciado son America/Bogota (UTC−5, sin horario de verano); en la base se guardan en UTC. | El enunciado lo indica en 4.1 y Odoo guarda `Datetime` en UTC. | Habría que guardar la zona por guía y convertir con ella. |
| S-02 | En el instante exacto del corte (salida − 4 h) la guía ya está CERRADA (`ahora >= corte`). | «Desde el corte la guía queda cerrada». | Cambiar `>=` por `>` en `_validate_business_rules` y en el estado del Resumen. |
| S-03 | La etiqueta es única en todo el sistema, no solo dentro de una guía. | «Una caja conserva su etiqueta durante todo el viaje». | La restricción pasaría a `UNIQUE(guia_id, etiqueta)`. |
| S-04 | Un reintento con la misma etiqueta y los mismos datos responde 201 con la caja ya registrada, sin crear otra. | El cliente no distingue entre «la registré ahora» y «ya estaba registrada»; ambas son éxito. | Responder 200 y ajustar el cliente. |
| S-05 | La misma etiqueta con otros datos o en otra guía responde 409 con el motivo nuevo `ETIQUETA_DUPLICADA`. | El contrato solo define `CUPO_EXCEDIDO` y `GUIA_CERRADA`, y este caso no es ninguno de los dos. | Usar 400 sobre el campo `etiqueta`. |
| S-06 | Sin token o con token inválido se responde 401. | El contrato no define este caso; 403 se reserva para «el rol no puede». | — |
| S-07 | El cuerpo se valida antes de buscar la guía: un cuerpo inválido para una guía inexistente responde 400. | Evita una consulta a la base con datos que igual se rechazan. | Invertir el orden en `post_caja`. |
| S-08 | `disponible_kg` = cupo − peso cobrable actual, con mínimo 0. | Es lo que el operario necesita ver antes de registrar. | — |
| S-09 | Las cajas iniciales de 4.1 tienen 200 tallos y etiquetas sintéticas `ET-1122-*`. | El enunciado no da esos datos y no afectan al peso. | Cargar los datos reales en `hooks.py`. |

## Decisiones

### D-01 Odoo 18 + PostgreSQL 15 en Docker Compose
- **Tema:** stack
- **Contexto:** la tecnología es libre entre las aprobadas por IAS y debe correr en local con pocos pasos.
- **Alternativas consideradas:**
  - FastAPI o Django + PostgreSQL: control total del HTTP, pero hay que construir desde cero el ORM, la seguridad y los datos iniciales.
  - Odoo 18 + PostgreSQL 15: ORM, transacciones, framework de pruebas y assets OWL incluidos; a cambio, su manejo de transacciones (aislamiento, cursores) condiciona el diseño.
- **Decisión:** Odoo 18 + PostgreSQL 15, orquestados con Docker Compose.
- **Por qué:** es el stack que mejor domino, trae lo necesario para las tres partes y se instala con un solo `docker compose up`.
- **Consecuencias y trade-offs:** dependo del aislamiento `REPEATABLE READ` de Odoo (ver D-04) y de sus convenciones de rutas.
- **Dónde se ve:** `docker-compose.yml`, `config/odoo.conf`.

### D-02 Estructura del módulo definida desde el inicio
- **Tema:** arquitectura
- **Contexto:** con 120 minutos y tres partes, necesitaba saber desde el principio dónde va cada pieza para no reorganizar a mitad de la prueba.
- **Alternativas consideradas:**
  - Crear archivos a medida que se necesitan: menos trabajo inicial, pero arriesga una estructura desordenada y commits de reubicación.
  - Estructura estándar de Odoo definida desde el inicio: orden y convención conocida por cualquier desarrollador Odoo, a cambio de unos minutos al comienzo y algunos archivos vacíos temporalmente.
- **Decisión:** definir la estructura completa al inicio, siguiendo la convención estándar de Odoo.
- **Por qué:** la convención facilita que un desarrollador recién llegado se ubique sin ayuda (lo pide GUIA-EXTENSION.md), y cada capa (modelos, controladores, seguridad, vistas, pruebas) queda en su carpeta esperada.
- **Consecuencias y trade-offs:** algunos archivos estarán vacíos hasta que los implemente; si el tiempo no alcanza, debo eliminar los que queden sin uso para no dejar código muerto.
- **Dónde se ve:** `addons/flores_cuarto_frio/`, commit «flores_cuarto_frio: estructura base del módulo».

### D-03 Totales acumulados en la guía en vez de recalcular
- **Tema:** rendimiento
- **Contexto:** la v1 leía todas las cajas de la guía en cada registro; con 600 o más cajas tardaba de 8 a 11 s (registros del 6 de mayo), por encima de la espera de 8 s de las tabletas. El requisito es POST p95 ≤ 300 ms con 950 cajas.
- **Alternativas consideradas:**
  - Recalcular con `SUM()` en SQL en cada registro: siempre exacto.
  - Campos `compute` almacenados de Odoo: cómodos, pero se recalculan sobre las n cajas.
  - Acumuladores en la guía (`cajas_count`, `fulls_total`, `peso_bruto_total`, `peso_volumetrico_total`) que se actualizan al insertar cada caja.
- **Decisión:** acumuladores en `flores.guia`, actualizados en la misma transacción que inserta la caja.
- **Por qué:** el tiempo de registro deja de depender del tamaño de la guía, que fue la causa de las esperas de la v1.
- **Consecuencias y trade-offs:** si alguien escribe en la tabla de cajas por fuera del orquestador, los totales se desincronizan. Lo mitigan la inmutabilidad de las cajas (D-10); queda pendiente una conciliación con `SUM()` como verificación nocturna.
- **Dónde se ve:** `models/flores_guia.py` (`_create_box_and_update_totals`).

### D-04 Bloqueo pesimista de la fila de la guía (`SELECT … FOR UPDATE`)
- **Tema:** datos / concurrencia
- **Contexto:** 6 tabletas registran a la vez en la misma guía y juntas nunca pueden superar el cupo.
- **Alternativas consideradas:**
  - Validar sin bloquear: dos tabletas leen el mismo disponible y ambas insertan, con lo que se excede el cupo.
  - Un solo `UPDATE … WHERE cobrable_nuevo <= cupo RETURNING`: atómico y en una sola instrucción, pero la regla de negocio queda en SQL.
  - `pg_advisory_xact_lock` por guía: no bloquea la fila, pero es menos explícito.
  - `SELECT … FOR UPDATE` sobre la guía y luego validar e insertar: serializa solo las tabletas de la misma guía y la regla queda en Python, fácil de probar.
- **Decisión:** `FOR UPDATE` sobre la fila de la guía e invalidación de la caché de los acumuladores antes de leerlos.
- **Por qué:** garantiza la regla del cupo y es el patrón más legible para defender y extender.
- **Consecuencias y trade-offs:** Odoo usa `REPEATABLE READ`. Si otra tableta confirma primero, PostgreSQL aborta con un error de serialización y Odoo reintenta la petición con esperas aleatorias. En una medición manual (6 hilos, 120 cajas FB, guía de 2000 kg) el cupo nunca se superó (80 aceptadas, cobrable 2000,0), pero el p95 del POST fue de unos 490 ms y el máximo de unos 11 s. Pendiente: hacer el registro en un cursor en `READ COMMITTED` para que el bloqueo espere en lugar de fallar (ver RIESGOS.md).
- **Dónde se ve:** `models/flores_guia.py` (`_lock_row`, `register_box_orchestrator`).

### D-05 La etiqueta como clave de idempotencia
- **Tema:** diseño / datos
- **Contexto:** el incidente de mayo registró la misma etiqueta 4 veces por reintentos del cliente. El Wi-Fi se cae hasta 20 s y cada caja debe facturarse una sola vez.
- **Alternativas consideradas:**
  - Cabecera `Idempotency-Key` generada por el cliente: estándar, pero el contrato no la incluye y requiere otra tabla.
  - Deduplicar solo en el cliente: no protege si el servidor ya procesó la petición.
  - `UNIQUE(etiqueta)` en la base y, ante un reintento, devolver la caja existente si los datos coinciden.
- **Decisión:** restricción `UNIQUE(etiqueta)` y resolución del reintento antes de validar corte y cupo.
- **Por qué:** la etiqueta ya identifica la caja física de forma única, así que no hace falta inventar otra clave. La restricción en la base protege incluso ante dos peticiones simultáneas (`UniqueViolation` dentro de un savepoint).
- **Consecuencias y trade-offs:** un reintento llegado después del corte igual responde 201 con la caja existente, lo cual es correcto porque se registró antes. Una etiqueta mal digitada que coincide con otra caja se rechaza con `ETIQUETA_DUPLICADA` (S-05).
- **Dónde se ve:** `models/flores_caja.py` (`_sql_constraints`), `models/flores_guia.py` (`_resolve_global_idempotency`, `_persist_box_safely`).

### D-06 `Decimal` para el peso cobrable
- **Tema:** datos
- **Contexto:** el cobrable se redondea hacia arriba al medio kilo y hay valores como 6,25 kg (QB) o 343,75. Con `float` un 375,0 puede quedar en 375,0000001 y subir a 375,5.
- **Alternativas consideradas:**
  - `float`: simple, pero con riesgo de error justo en el borde del cupo.
  - Enteros en gramos o centésimas: exactos, pero el contrato y Odoo trabajan en kg.
  - `Decimal` en el cálculo y columnas `numeric` (`digits`) en la base.
- **Decisión:** `Decimal(str(valor))` en todos los cálculos y `ROUND_CEILING` sobre el doble del valor.
- **Por qué:** el caso borde de la caja 7 (exactamente 375,0) debe aceptarse siempre.
- **Consecuencias y trade-offs:** hay conversiones `float` ↔ `Decimal` en los bordes del ORM.
- **Dónde se ve:** `models/flores_guia.py` (`BOX_SPECS`, `_calc_chargeable_kg`).

### D-07 El estado de la guía se calcula con la hora, no se guarda
- **Tema:** diseño
- **Contexto:** la guía se cierra en el corte (salida − 4 h).
- **Alternativas consideradas:**
  - Un campo `estado` que cierre una tarea programada: puede atrasarse y dejar registrar cajas después del corte.
  - Calcular el estado en cada lectura y escritura a partir de `salida` y la hora actual.
- **Decisión:** calcularlo siempre; la hora se lee de un único método `_get_current_utc_datetime`.
- **Por qué:** no hay ventana en la que la guía siga abierta por error, y las pruebas pueden fijar la hora.
- **Consecuencias y trade-offs:** no permite reabrir manualmente una guía; si se necesitara, haría falta un campo de cierre manual.
- **Dónde se ve:** `models/flores_guia.py` (`_get_corte_utc`, `_validate_business_rules`, `_build_resumen_dict`).

### D-08 Rutas `type='http'` con JSON propio y `readonly=False` en el POST
- **Tema:** arquitectura
- **Contexto:** el contrato es REST con códigos 201, 400, 403, 404 y 409 y cuerpos JSON planos.
- **Alternativas consideradas:**
  - `type='json'` de Odoo: envuelve todo en JSON-RPC y siempre responde 200, lo que rompe el contrato.
  - Un módulo REST de terceros (por ejemplo, FastAPI para Odoo): añade una dependencia que no está aprobada.
  - `type='http'` y armar la respuesta con `Response(json.dumps(...), status=...)`.
- **Decisión:** `type='http'`, `auth='none'`, `csrf=False`; el POST declara `readonly=False`.
- **Por qué:** es la única forma nativa de cumplir el contrato. En Odoo 18 las rutas `auth='none'` usan por defecto un cursor de solo lectura: el `FOR UPDATE` fallaba y Odoo repetía toda la petición, con más latencia y un error en el log por cada caja.
- **Consecuencias y trade-offs:** la validación y la serialización se escriben a mano.
- **Dónde se ve:** `controllers/api_v1.py`.

### D-09 Sesión simulada con tokens fijos
- **Tema:** seguridad
- **Contexto:** el enunciado pide simular la sesión; el token identifica persona, rol y tableta.
- **Alternativas consideradas:**
  - Usuarios de Odoo con grupos y API keys nativas (`res.users.apikeys`): más real, pero más configuración.
  - Un diccionario de tokens fijos en el controlador.
- **Decisión:** diccionario `DEMO_TOKENS` con un token por tableta (CF-01 a CF-06) y uno de COMERCIAL.
- **Por qué:** cumple la simulación pedida en poco tiempo, y el resto del código solo depende de `actor = {usuario, rol, tableta}`.
- **Integración con la identidad corporativa:** reemplazar `_authenticate` por la validación de un JWT de OpenID Connect del proveedor corporativo (por ejemplo, Entra ID): firma y expiración contra el JWKS, rol a partir del claim de grupos, y tableta a partir de un certificado de dispositivo o del registro de la tableta. Sesiones cortas por turno, porque las tabletas se comparten.
- **Consecuencias y trade-offs:** los tokens están en el código; no sirve para producción.
- **Dónde se ve:** `controllers/api_v1.py` (`DEMO_TOKENS`, `_authenticate`).

### D-10 Cajas inmutables
- **Tema:** datos / seguridad
- **Contexto:** «Las cajas no se modifican ni se eliminan».
- **Alternativas consideradas:**
  - Solo quitar permisos en el ACL: `sudo()` los saltaría.
  - Un trigger en PostgreSQL: lo más fuerte, pero código fuera del ORM.
  - Sobrescribir `write` y `unlink` para que lancen `UserError`, y además ACL sin escritura ni borrado.
- **Decisión:** sobrescritura de `write`/`unlink` y ACL de solo lectura y creación para cajas.
- **Por qué:** protege incluso bajo `sudo()` y se prueba fácilmente.
- **Consecuencias y trade-offs:** un SQL directo podría modificar cajas. El retiro por calidad (GUIA-EXTENSION.md) se modelará como un registro nuevo, no como un cambio de la caja. El ACL de `flores.guia` aún permite escritura a usuarios internos: deuda pendiente.
- **Dónde se ve:** `models/flores_caja.py`, `security/ir.model.access.csv`.

### D-11 Información comercial filtrada por rol en el serializador y sin caché
- **Tema:** seguridad
- **Contexto:** cliente, tarifa y flete solo para COMERCIAL; las tabletas se comparten entre tres turnos.
- **Alternativas consideradas:**
  - `groups=` en los campos del modelo: exige usuarios reales de Odoo, y el controlador usa `sudo()`.
  - Filtrar en el serializador según el rol del token, y prohibir la caché de las respuestas.
- **Decisión:** `_build_resumen_dict` solo agrega esos campos si `rol == "COMERCIAL"`; todas las respuestas llevan `Cache-Control: no-store` y `Vary: Authorization`.
- **Por qué:** el dato nunca sale del servidor hacia un operario, y la tableta no lo guarda.
- **Consecuencias y trade-offs:** la protección depende de una sola capa en el servidor. Con usuarios reales (D-09) agregaría `groups=` en los campos como segunda capa.
- **Dónde se ve:** `models/flores_guia.py` (`_build_resumen_dict`), `controllers/api_v1.py` (`_json_response`).

### D-12 `sudo()` en el controlador
- **Tema:** seguridad
- **Contexto:** con `auth='none'` no hay usuario de Odoo en la petición.
- **Alternativas consideradas:**
  - Un usuario técnico con permisos mínimos y `with_user()`.
  - `sudo()` después de validar el token y el rol.
- **Decisión:** `sudo()` solo después de `_authenticate` y de la validación del rol.
- **Por qué:** es lo mínimo para operar con la sesión simulada.
- **Consecuencias y trade-offs:** cualquier error en la autorización expone todo. Con identidad real se cambiaría por `with_user(usuario_autenticado)`.
- **Dónde se ve:** `controllers/api_v1.py`.

### D-13 Índice compuesto para las últimas 20 cajas
- **Tema:** rendimiento
- **Contexto:** GET p95 ≤ 200 ms con 950 cajas; el Resumen incluye las 20 más recientes.
- **Alternativas consideradas:**
  - Solo el índice de `guia_id`: obliga a ordenar en memoria las cajas de la guía.
  - Índice `(guia_id, registrado_en DESC, id DESC)`.
- **Decisión:** el índice compuesto, creado en `init()`.
- **Por qué:** PostgreSQL lee las 20 filas directamente del índice, sin ordenar.
- **Consecuencias y trade-offs:** un índice más que mantener en cada inserción (costo despreciable).
- **Dónde se ve:** `models/flores_caja.py` (`init`).

### D-14 Datos iniciales con `post_init_hook` usando el mismo orquestador
- **Tema:** datos
- **Contexto:** hay que cargar las 2 guías de 4.1 y sus 32 cajas ya registradas.
- **Alternativas consideradas:**
  - Archivos XML de datos: declarativos, pero insertan cajas sin actualizar los acumuladores de la guía.
  - Un `post_init_hook` que registra cada caja con `register_box_orchestrator`.
- **Decisión:** el hook, con la hora fijada a las 01:00 del 23 de noviembre (ambas guías abiertas).
- **Por qué:** los datos iniciales pasan por las mismas reglas que una caja real, así que los totales siempre cuadran.
- **Consecuencias y trade-offs:** el hook usa `unittest.mock.patch` para fijar la hora, algo propio de pruebas dentro de código de producción. Mejora pendiente: un parámetro `now_utc` opcional en el orquestador.
- **Dónde se ve:** `hooks.py`.

### D-15 Pruebas HTTP de extremo a extremo con un solo comando
- **Tema:** pruebas
- **Contexto:** las pruebas deben cubrir las 8 cajas en orden y a su hora, más sus bordes, y ejecutarse con un solo comando.
- **Alternativas consideradas:**
  - `TransactionCase` sobre los modelos: más rápidas, pero no prueban el contrato HTTP.
  - `HttpCase` contra los endpoints reales, con el reloj simulado mediante `patch`.
- **Decisión:** `HttpCase` en una base efímera `flores_test`, lanzada por `scripts/run_all_tests.sh`.
- **Por qué:** prueba lo que se entrega (códigos, cuerpos, roles) y no solo la lógica interna.
- **Qué cubren:** las 8 cajas y el borde de 375,0; el corte exacto y un segundo antes; los bordes de peso (0; 0,1; 40; 40,1; 17,25), de tallos (0; 1; 600; 601) y de etiqueta; los códigos 401, 403 y 404; el aislamiento de la información comercial; la idempotencia; `ETIQUETA_DUPLICADA`; la inmutabilidad.
- **Qué no cubren aún:** la concurrencia automatizada (solo medida a mano, ver D-04) y el p95 con 950 cajas.
- **Dónde se ve:** `tests/test_api_v1.py`, `scripts/run_all_tests.sh`, servicio `odoo-tests` en `docker-compose.yml`.

## Lo que dejé fuera y por qué
- Prueba automatizada de concurrencia y medición de p95 con 950 cajas: se priorizaron las reglas de negocio y el contrato.
- `groups=` en los campos comerciales: requiere usuarios reales de Odoo (D-09, D-11).

## Si tuviera más tiempo
- Hacer el registro en un cursor `READ COMMITTED` para eliminar los reintentos por serialización (D-04).
- Pasar la hora como parámetro del orquestador en lugar de usar `patch` en `hooks.py` (D-14).
- Quitar el permiso de escritura de `flores.guia` a los usuarios internos (D-10).
