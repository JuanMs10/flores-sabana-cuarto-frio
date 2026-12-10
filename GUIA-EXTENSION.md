# Guía de extensión — Retiro de una caja por reclamo de calidad

Esta guía permite a un desarrollador recién llegado agregar, en el servidor y en la pantalla, que **Comercial retire de una guía abierta, con un motivo, una caja que la finca reclama por calidad**. Sigue los pasos en orden; cada uno dice qué archivo tocar y cómo comprobarlo.

Antes de empezar, lee en `DECISIONES.md` las decisiones D-03 (totales de la guía), D-04 (bloqueo), D-08 (rutas) y D-10 (cajas inmutables): esta extensión las reutiliza.

## 1. Reglas que no se pueden romper

1. **Las cajas no se modifican ni se eliminan.** `flores.caja` bloquea `write()` y `unlink()` por trazabilidad. Un retiro **no cambia la caja**: se guarda como un registro nuevo e inmutable en otro modelo, `flores.caja.retiro`.
2. **Solo el rol COMERCIAL** puede retirar. Un operario recibe `403`.
3. **Solo con la guía ABIERTA** (antes del corte). Después del corte se responde `409 GUIA_CERRADA`.
4. **El motivo es obligatorio**, de 5 a 300 caracteres después de quitar espacios.
5. **Una caja se retira una sola vez.** Un segundo intento responde `409 CAJA_YA_RETIRADA`.
6. **El cupo se libera al instante y en O(1).** Con la fila de la guía bloqueada (`FOR UPDATE`), se crea el retiro y se restan de los totales 1 caja, sus fulls, su peso bruto y su peso volumétrico. Nunca se recalcula sumando todas las cajas.
7. **El Resumen deja de mostrar la caja retirada** en `ultimas_cajas`, y `cajas`, `fulls`, `peso_cobrable_kg` y `disponible_kg` ya no la cuentan.
8. **La etiqueta sigue ocupada.** Una caja retirada no se puede volver a registrar con la misma etiqueta: si la finca la reempaca, la caja nueva llega con etiqueta nueva. Un POST con la etiqueta retirada y los mismos datos responde `201` con la caja existente (idempotencia, D-05) y **no** vuelve a sumar cupo.

## 2. Contrato del endpoint nuevo

Se usa `POST` sobre un recurso «retiro» y no `DELETE`, porque no se borra nada: se registra un evento.

```text
POST /api/v1/guias/{numero}/cajas/{etiqueta}/retiro        solo rol COMERCIAL
Authorization: Bearer <token>
Cuerpo:
{ "motivo": "Botrytis detectada por la finca en el control de calidad" }

201: { "id": "...", "etiqueta": "ET-1123-00512", "guia": "912-40017356",
       "motivo": "...", "retirado_por": "com_elena",
       "retirado_en": "2026-11-23T15:40:00-05:00", "resumen": Resumen }
400: { "errores": [ { "campo": "motivo", "mensaje": "..." } ] }
401: { "mensaje": "No autenticado." }
403: { "mensaje": "Solo el rol COMERCIAL puede retirar cajas." }
404: { "mensaje": "La guía no existe." } | { "mensaje": "La caja no existe en esta guía." }
409: { "motivo": "GUIA_CERRADA" | "CAJA_YA_RETIRADA", "mensaje": "...", "resumen": Resumen }
```

Para el cliente, `409 CAJA_YA_RETIRADA` después de un reintento por falla de red significa que el retiro **ya quedó hecho**: debe tratarlo como éxito y mostrar el Resumen que viene en la respuesta.

## 3. Servidor (Odoo 18)

Todas las rutas son relativas a `addons/flores_cuarto_frio/`.

### 3.1 Modelo del retiro — `models/flores_caja_retiro.py` (archivo nuevo)

```python
from odoo import fields, models
from odoo.exceptions import UserError


class FloresCajaRetiro(models.Model):
    _name = "flores.caja.retiro"
    _description = "Retiro de caja por reclamo de calidad (inmutable)"

    caja_id = fields.Many2one("flores.caja", required=True, ondelete="restrict", index=True)
    guia_id = fields.Many2one("flores.guia", required=True, ondelete="restrict", index=True)
    motivo = fields.Char(required=True)
    retirado_por = fields.Char(required=True)
    retirado_en = fields.Datetime(required=True)

    _sql_constraints = [
        ("caja_retiro_unique", "unique(caja_id)", "Esta caja ya fue retirada."),
    ]

    def write(self, vals):
        """Impide modificar un retiro para conservar la trazabilidad."""
        raise UserError("Los retiros de cajas no pueden modificarse.")

    def unlink(self):
        """Impide eliminar un retiro para conservar la trazabilidad."""
        raise UserError("Los retiros de cajas no pueden eliminarse.")
```

### 3.2 Registrar el modelo, la relación y los permisos

1. `models/__init__.py`, al final:

   ```python
   from . import flores_caja_retiro
   ```

2. `models/flores_caja.py`, junto a los demás campos. Es un `One2many`: **no** agrega columnas a la tabla de cajas ni escribe en ellas.

   ```python
   retiro_ids = fields.One2many("flores.caja.retiro", "caja_id", string="Retiros")
   ```

3. `security/ir.model.access.csv`, una línea nueva sin permiso de escritura ni de borrado:

   ```text
   access_flores_caja_retiro_user,flores.caja.retiro.user,model_flores_caja_retiro,base.group_user,1,0,1,0
   ```

### 3.3 Lógica en `models/flores_guia.py`

1. En `_build_resumen_dict`, excluye las cajas retiradas de las últimas 20:

   ```python
   ultimas = self.env["flores.caja"].search(
       [("guia_id", "=", self.id), ("retiro_ids", "=", False)],
       order="registrado_en desc, id desc",
       limit=20,
   )
   ```

2. Agrega el orquestador del retiro y su método de persistencia. Siguen el mismo patrón que `register_box_orchestrator`: bloquear la guía, validar y persistir. `BOX_SPECS` y `Decimal` ya están importados en el archivo.

   ```python
   def retire_box_orchestrator(self, etiqueta, motivo, actor_info):
       """Retira una caja de la guía abierta: bloquea, valida y descuenta los totales en O(1)."""
       self.ensure_one()
       self._lock_row()
       now_utc = self._get_current_utc_datetime()
       rol = actor_info["rol"]

       if now_utc >= self._get_corte_utc():
           return 409, {
               "motivo": "GUIA_CERRADA",
               "mensaje": "No se pueden retirar cajas de una guía cerrada.",
               "resumen": self._build_resumen_dict(rol, now_utc),
           }

       caja = self.env["flores.caja"].search(
           [("guia_id", "=", self.id), ("etiqueta", "=", etiqueta)], limit=1
       )
       if not caja:
           return 404, {"mensaje": "La caja no existe en esta guía."}
       if caja.retiro_ids:
           return 409, {
               "motivo": "CAJA_YA_RETIRADA",
               "mensaje": f"La caja {etiqueta} ya fue retirada.",
               "resumen": self._build_resumen_dict(rol, now_utc),
           }

       retiro = self._persist_retiro_and_discount_totals(caja, motivo, actor_info, now_utc)
       return 201, {
           "id": str(retiro.id),
           "etiqueta": caja.etiqueta,
           "guia": self.numero,
           "motivo": retiro.motivo,
           "retirado_por": retiro.retirado_por,
           "retirado_en": self._format_bogota_iso(retiro.retirado_en),
           "resumen": self._build_resumen_dict(rol, now_utc),
       }

   def _persist_retiro_and_discount_totals(self, caja, motivo, actor_info, now_utc):
       """Crea el retiro y resta la caja de los totales de la guía, en Decimal."""
       spec = BOX_SPECS[caja.tipo]
       retiro = self.env["flores.caja.retiro"].create({
           "caja_id": caja.id,
           "guia_id": self.id,
           "motivo": motivo,
           "retirado_por": actor_info["usuario"],
           "retirado_en": now_utc,
       })
       self.write({
           "cajas_count": self.cajas_count - 1,
           "fulls_total": float(Decimal(str(self.fulls_total)) - spec["fulls"]),
           "peso_bruto_total": float(
               Decimal(str(self.peso_bruto_total)) - Decimal(str(caja.peso_bruto_kg))
           ),
           "peso_volumetrico_total": float(
               Decimal(str(self.peso_volumetrico_total)) - spec["vol_kg"]
           ),
       })
       return retiro
   ```

   No uses `max(0, …)` en las restas: si un total quedara negativo, sería porque los totales ya estaban mal (R-07 en RIESGOS.md), y ocultarlo lo empeora.

### 3.4 Ruta en `controllers/api_v1.py`

Agrégala dentro de `FloresApiV1Controller`. **`readonly=False` es obligatorio:** en Odoo 18 las rutas `auth='none'` abren por defecto un cursor de solo lectura, el `FOR UPDATE` falla y Odoo repite toda la petición (D-08).

```python
@http.route(
    "/api/v1/guias/<string:numero>/cajas/<string:etiqueta>/retiro",
    type="http",
    auth="none",
    methods=["POST"],
    csrf=False,
    readonly=False,
)
def post_retiro_caja(self, numero, etiqueta, **kwargs):
    """Orquestador POST retiro: exige rol COMERCIAL, valida el motivo y delega en la guía."""
    actor = self._authenticate()
    if not actor:
        return self._json_response({"mensaje": "No autenticado."}, status=401)
    if actor["rol"] != "COMERCIAL":
        return self._json_response(
            {"mensaje": "Solo el rol COMERCIAL puede retirar cajas."}, status=403
        )

    payload, parse_errors = self._parse_json_body()
    if parse_errors:
        return self._json_response({"errores": parse_errors}, status=400)

    motivo = payload.get("motivo") if isinstance(payload, dict) else None
    motivo = motivo.strip() if isinstance(motivo, str) else ""
    if not 5 <= len(motivo) <= 300:
        return self._json_response(
            {"errores": [{"campo": "motivo", "mensaje": "Debe tener entre 5 y 300 caracteres."}]},
            status=400,
        )

    guia = request.env["flores.guia"].sudo().search([("numero", "=", numero)], limit=1)
    if not guia:
        return self._json_response({"mensaje": "La guía no existe."}, status=404)

    status_code, body = guia.retire_box_orchestrator(etiqueta, motivo, actor)
    return self._json_response(body, status=status_code)
```

### 3.5 Actualizar el módulo

Hay un modelo y una tabla nuevos, así que el módulo se debe **actualizar** (`-u`); reiniciar Odoo no basta:

```bash
docker compose run --rm odoo odoo -d flores -u flores_cuarto_frio --stop-after-init && docker compose restart odoo
```

Comprobación rápida, con la guía abierta y una etiqueta que exista en ella:

```bash
curl -s -X POST -H "Authorization: Bearer tok-comercial" -H "Content-Type: application/json" \
  -d '{"motivo":"Reclamo de calidad de la finca"}' \
  http://localhost:8090/api/v1/guias/<numero>/cajas/<etiqueta>/retiro
```

## 4. Pantalla

Solo Comercial ve el botón «Retirar», y solo con la guía ABIERTA. El operario no ve ningún cambio.

### 4.1 Plantilla — `views/cuarto_frio_templates.xml`

1. En el `<thead>` de la tabla de últimas cajas, después de `<th scope="col">Tableta</th>`:

   ```xml
   <th scope="col" id="th-accion" hidden="hidden">Acción</th>
   ```

2. Justo antes de la etiqueta `<script>`, el diálogo. `<dialog>` con `showModal()` atrapa el foco y se cierra con Escape sin código adicional.

   ```xml
   <dialog id="dialog-retiro" aria-labelledby="titulo-dialog-retiro">
       <form id="form-retiro" novalidate="novalidate">
           <h2 id="titulo-dialog-retiro">Retirar caja por calidad</h2>
           <p>Caja: <strong id="retiro-etiqueta">--</strong></p>
           <div class="field-group">
               <label for="input-motivo-retiro">Motivo del retiro (5 a 300 caracteres)</label>
               <textarea id="input-motivo-retiro" rows="3" maxlength="300" class="input-lg"
                         aria-describedby="err-motivo"/>
               <p id="err-motivo" class="field-error" role="alert"/>
           </div>
           <div class="two-col">
               <button type="button" id="btn-cancelar-retiro" class="btn-secondary">Cancelar</button>
               <button type="submit" id="btn-confirmar-retiro" class="btn-primary">Confirmar retiro</button>
           </div>
       </form>
   </dialog>
   ```

### 4.2 Estilos — `static/src/css/cuarto_frio.css`

```css
dialog { max-width: 560px; width: 90%; border: 2px solid var(--border); border-radius: 8px; padding: 20px; }
dialog::backdrop { background: rgba(17, 24, 39, 0.6); }
.btn-retirar { min-height: 44px; padding: 8px 14px; font-weight: 700; }
```

### 4.3 Lógica — `static/src/js/cuarto_frio.js`

1. En `state`, agrega `retiro: null`.
2. En `cacheDom()`:

   ```javascript
   dom.thAccion = document.getElementById("th-accion");
   dom.dialogRetiro = document.getElementById("dialog-retiro");
   dom.formRetiro = document.getElementById("form-retiro");
   dom.retiroEtiqueta = document.getElementById("retiro-etiqueta");
   dom.motivo = document.getElementById("input-motivo-retiro");
   dom.errMotivo = document.getElementById("err-motivo");
   dom.btnCancelarRetiro = document.getElementById("btn-cancelar-retiro");
   ```

3. En `renderResumen()`, reemplaza la línea `renderUltimasCajas(resumen.ultimas_cajas || []);` por:

   ```javascript
   const puedeRetirar = isComercial && resumen.estado === "ABIERTA";
   dom.thAccion.hidden = !puedeRetirar;
   renderUltimasCajas(resumen.ultimas_cajas || [], puedeRetirar);
   ```

4. Reemplaza `renderUltimasCajas` por esta versión, que agrega el botón por fila:

   ```javascript
   function renderUltimasCajas(cajas, puedeRetirar) {
       dom.tbodyUltimas.textContent = "";
       cajas.forEach((c) => {
           const tr = document.createElement("tr");
           [c.etiqueta, c.tipo, c.producto, c.peso_bruto_kg.toFixed(1), c.tableta].forEach((val) => {
               const td = document.createElement("td");
               td.textContent = String(val);
               tr.appendChild(td);
           });
           if (puedeRetirar) {
               const td = document.createElement("td");
               const btn = document.createElement("button");
               btn.type = "button";
               btn.className = "btn-secondary btn-retirar";
               btn.textContent = "Retirar";
               btn.setAttribute("aria-label", `Retirar caja ${c.etiqueta}`);
               btn.addEventListener("click", () => abrirDialogoRetiro(c.etiqueta, btn));
               td.appendChild(btn);
               tr.appendChild(td);
           }
           dom.tbodyUltimas.appendChild(tr);
       });
   }
   ```

5. Agrega estas tres funciones antes de `init()`:

   ```javascript
   function abrirDialogoRetiro(etiqueta, origen) {
       state.retiro = { etiqueta, origen };
       dom.retiroEtiqueta.textContent = etiqueta;
       dom.motivo.value = "";
       dom.motivo.removeAttribute("aria-invalid");
       dom.errMotivo.textContent = "";
       dom.dialogRetiro.showModal();
       dom.motivo.focus();
   }

   function alCerrarDialogoRetiro() {
       // WCAG 2.4.3: el foco vuelve al botón que abrió el diálogo, si sigue en pantalla.
       const origen = state.retiro && state.retiro.origen;
       state.retiro = null;
       if (origen && origen.isConnected) origen.focus();
   }

   async function handleRetiroSubmit(evt) {
       evt.preventDefault();
       const motivo = dom.motivo.value.trim();
       if (motivo.length < 5 || motivo.length > 300) {
           dom.errMotivo.textContent = "Debe tener entre 5 y 300 caracteres.";
           dom.motivo.setAttribute("aria-invalid", "true");
           dom.motivo.focus();
           return;
       }
       const numero = dom.selectGuia.value;
       const etiqueta = state.retiro.etiqueta;
       try {
           const resp = await fetchWithTimeout(
               `/api/v1/guias/${encodeURIComponent(numero)}/cajas/${encodeURIComponent(etiqueta)}/retiro`,
               {
                   method: "POST",
                   headers: { "Content-Type": "application/json", Authorization: "Bearer " + state.token },
                   body: JSON.stringify({ motivo }),
               }
           );
           const body = await resp.json();
           if (resp.status === 201 || (resp.status === 409 && body.motivo === "CAJA_YA_RETIRADA")) {
               dom.dialogRetiro.close();
               renderResumen(body.resumen);
               showBanner(dom.alertaGlobal, `Caja ${etiqueta} retirada de la guía.`, "ok");
               return;
           }
           if (resp.status === 400 && body.errores) {
               dom.errMotivo.textContent = body.errores[0].mensaje;
               dom.motivo.setAttribute("aria-invalid", "true");
               dom.motivo.focus();
               return;
           }
           dom.dialogRetiro.close();
           if (body.resumen) renderResumen(body.resumen);
           showBanner(dom.alertaGlobal, body.mensaje || `Error HTTP ${resp.status}.`, "err");
       } catch (_networkErr) {
           // El diálogo queda abierto con el motivo escrito; reintentar es seguro.
           dom.errMotivo.textContent = "Sin conexión. El motivo se conserva; presione «Confirmar retiro» de nuevo.";
       }
   }
   ```

6. En `init()`, registra los eventos:

   ```javascript
   dom.formRetiro.addEventListener("submit", handleRetiroSubmit);
   dom.btnCancelarRetiro.addEventListener("click", () => dom.dialogRetiro.close());
   dom.dialogRetiro.addEventListener("close", alCerrarDialogoRetiro);
   ```

## 5. Pruebas

Ejecuta todo con `./scripts/run_all_tests.sh`. Debe terminar con «Todas las pruebas pasaron.».

### 5.1 Servidor — en `tests/test_api_v1.py`

Agrega el helper y los casos dentro de `TestFloresApiV1`. Las cajas iniciales de la guía 912-40017356 tienen etiquetas `ET-1122-02001` a `ET-1122-02018`; la primera es una HB de 16,3 kg.

```python
def _post_retiro(self, numero, etiqueta, token, motivo, utc_dt):
    """Ejecuta POST /retiro simulando el reloj UTC exacto."""
    with patch(CLOCK_TARGET, return_value=utc_dt):
        return self.url_open(
            f"/api/v1/guias/{numero}/cajas/{etiqueta}/retiro",
            data=json.dumps({"motivo": motivo}),
            headers=self._headers(token),
        )

def test_07_retiro_por_calidad(self):
    """Comercial retira una caja: libera cupo, no borra la caja y no permite repetir."""
    dt = datetime(2026, 11, 23, 18, 0)
    guia, etiqueta = "912-40017356", "ET-1122-02001"
    motivo = "Botrytis reportada por la finca"

    # Un operario no puede retirar
    r = self._post_retiro(guia, etiqueta, "tok-cf-01", motivo, dt)
    self.assertEqual(r.status_code, 403)

    # Motivo demasiado corto
    r = self._post_retiro(guia, etiqueta, "tok-comercial", "mal", dt)
    self.assertEqual(r.status_code, 400)
    self.assertEqual(r.json()["errores"][0]["campo"], "motivo")

    # Retiro válido: 18 -> 17 cajas; el volumétrico baja de 300 a 287,5 y el disponible sube de 75 a 87,5
    r = self._post_retiro(guia, etiqueta, "tok-comercial", motivo, dt)
    self.assertEqual(r.status_code, 201)
    resumen = r.json()["resumen"]
    self.assertEqual(resumen["cajas"], 17)
    self.assertEqual(resumen["disponible_kg"], 87.5)
    self.assertNotIn(etiqueta, [c["etiqueta"] for c in resumen["ultimas_cajas"]])

    # Segundo retiro de la misma caja
    r = self._post_retiro(guia, etiqueta, "tok-comercial", motivo, dt)
    self.assertEqual(r.status_code, 409)
    self.assertEqual(r.json()["motivo"], "CAJA_YA_RETIRADA")

    # La caja sigue existiendo y el retiro es inmutable
    caja = self.env["flores.caja"].search([("etiqueta", "=", etiqueta)])
    self.assertTrue(caja)
    with self.assertRaises(UserError):
        caja.retiro_ids.write({"motivo": "otro"})
    with self.assertRaises(UserError):
        caja.retiro_ids.unlink()

def test_08_retiro_guia_cerrada(self):
    """Después del corte (04:15 COT = 09:15 UTC) no se puede retirar."""
    r = self._post_retiro(
        "912-40017402", "ET-1122-01001", "tok-comercial",
        "Reclamo de calidad", datetime(2026, 11, 23, 9, 15),
    )
    self.assertEqual(r.status_code, 409)
    self.assertEqual(r.json()["motivo"], "GUIA_CERRADA")
```

### 5.2 Pantalla — en `e2e/cuarto_frio.spec.js`

Usa la guía de registro (`GUIA_REGISTRO`), que está abierta: la prueba registra una caja por la API como operario y luego la retira desde la pantalla como Comercial.

```javascript
test("Comercial retira una caja por calidad y se libera el cupo", async ({ page }) => {
    const etiqueta = `ET-1123-${String(Date.now()).slice(-5)}`;
    const alta = await page.request.post(`/api/v1/guias/${GUIA_REGISTRO.numero}/cajas`, {
        headers: { Authorization: "Bearer tok-cf-01" },
        data: { etiqueta, tipo: "HB", producto: "ROSA", tallos: 200, peso_bruto_kg: 12.5 },
    });
    expect(alta.status()).toBe(201);

    await abrirGuia(page, GUIA_REGISTRO);
    // El operario no ve la columna de acción
    await expect(page.locator("#th-accion")).toBeHidden();

    await page.selectOption("#select-sesion", "tok-comercial");
    await expect(page.locator("#panel-comercial")).toBeVisible();
    const cajasAntes = Number(await page.locator("#kpi-cajas").textContent());
    await page.getByRole("button", { name: `Retirar caja ${etiqueta}` }).click();
    await expect(page.locator("#dialog-retiro")).toBeVisible();

    // El diálogo abierto también debe pasar axe
    const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
    expect(results.violations).toEqual([]);

    await page.fill("#input-motivo-retiro", "Botrytis reportada por la finca");
    await page.click("#btn-confirmar-retiro");
    await expect(page.locator("#alerta-global")).toContainText(`Caja ${etiqueta} retirada`);
    await expect(page.locator("#kpi-cajas")).toHaveText(String(cajasAntes - 1));
});
```

Después de cambiar a Comercial, la prueba espera el panel comercial antes de leer `cajasAntes`; así se asegura de que ya cargó el Resumen de ese rol.

## 6. Antes de hacer commit

- [ ] `./scripts/run_all_tests.sh` termina con «Todas las pruebas pasaron.».
- [ ] La pantalla como operario se ve igual que antes, sin columna «Acción».
- [ ] Nueva entrada en `DECISIONES.md` (por ejemplo: «Retiro como evento inmutable en vez de modificar la caja»), con sus alternativas.
- [ ] El endpoint nuevo queda documentado en el README.
- [ ] Commits pequeños y en español; por ejemplo: `feat: modelo de retiro de caja`, `feat: endpoint de retiro para Comercial`, `feat: botón y diálogo de retiro en la pantalla`, `test: pruebas del retiro de cajas`.
