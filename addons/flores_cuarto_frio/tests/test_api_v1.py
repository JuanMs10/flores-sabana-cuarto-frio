import json
from datetime import datetime
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import HttpCase, tagged

CLOCK_TARGET = (
    "odoo.addons.flores_cuarto_frio.models.flores_guia"
    ".FloresGuia._get_current_utc_datetime"
)


@tagged("post_install", "-at_install")
class TestFloresApiV1(HttpCase):

    def _headers(self, token=None):
        """Construye encabezados HTTP con o sin token Bearer."""
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _post_box(self, numero, token, payload, utc_dt):
        """Ejecuta POST /cajas simulando el reloj UTC exacto."""
        with patch(CLOCK_TARGET, return_value=utc_dt):
            return self.url_open(
                f"/api/v1/guias/{numero}/cajas",
                data=json.dumps(payload),
                headers=self._headers(token),
            )

    def _get_guia(self, numero, token, utc_dt=None):
        """Ejecuta GET /guias/{numero} opcionalmente con reloj simulado."""
        if utc_dt is None:
            return self.url_open(
                f"/api/v1/guias/{numero}", headers=self._headers(token)
            )
        with patch(CLOCK_TARGET, return_value=utc_dt):
            return self.url_open(
                f"/api/v1/guias/{numero}", headers=self._headers(token)
            )

    def _assert_validation_error(self, resp, expected_field):
        """Verifica respuesta 400 y presencia del campo fallido en errores."""
        self.assertEqual(resp.status_code, 400)
        campos = [e["campo"] for e in resp.json().get("errores", [])]
        self.assertIn(expected_field, campos)

    def test_01_ocho_cajas_en_orden_y_borde_375(self):
        """Orquestador: ejecuta las 8 cajas de 4.1 en orden, a su hora y verifica el borde 375.0."""
        casos = [
            # 1: 03:52 COT (08:52 UTC) -> 201 (cobrable 241.0 <= 250)
            ("912-40017402", "tok-cf-02", datetime(2026, 11, 23, 8, 52),
             {"etiqueta": "ET-1123-00105", "tipo": "QB", "producto": "CLAVEL", "tallos": 200, "peso_bruto_kg": 4.3},
             201, None),
            # 2: 04:21 COT (09:21 UTC) -> 409 GUIA_CERRADA (corte fue 04:15 COT)
            ("912-40017402", "tok-cf-02", datetime(2026, 11, 23, 9, 21),
             {"etiqueta": "ET-1123-00131", "tipo": "QB", "producto": "ROSA", "tallos": 100, "peso_bruto_kg": 8.8},
             409, "GUIA_CERRADA"),
            # 3: 14:05 COT (19:05 UTC) -> 201 (cobrable 312.5)
            ("912-40017356", "tok-cf-01", datetime(2026, 11, 23, 19, 5),
             {"etiqueta": "ET-1123-00512", "tipo": "HB", "producto": "ROSA", "tallos": 250, "peso_bruto_kg": 17.2},
             201, None),
            # 4: 14:07 COT (19:07 UTC) -> 201 (cobrable 337.5)
            ("912-40017356", "tok-cf-04", datetime(2026, 11, 23, 19, 7),
             {"etiqueta": "ET-1123-00517", "tipo": "FB", "producto": "HORTENSIA", "tallos": 60, "peso_bruto_kg": 14.8},
             201, None),
            # 5: 14:20 COT (19:20 UTC) -> 201 (vol 343.75 -> cobrable 344.0)
            ("912-40017356", "tok-cf-01", datetime(2026, 11, 23, 19, 20),
             {"etiqueta": "ET-1123-00540", "tipo": "QB", "producto": "ROSA", "tallos": 125, "peso_bruto_kg": 9.6},
             201, None),
            # 6: 15:02 COT (20:02 UTC) -> 201 (vol 368.75 -> cobrable 369.0)
            ("912-40017356", "tok-cf-04", datetime(2026, 11, 23, 20, 2),
             {"etiqueta": "ET-1123-00588", "tipo": "FB", "producto": "HORTENSIA", "tallos": 55, "peso_bruto_kg": 13.9},
             201, None),
            # 7: 15:30 COT (20:30 UTC) -> 201 (borde exacto: 375.0 kg, disponible 0.0)
            ("912-40017356", "tok-cf-03", datetime(2026, 11, 23, 20, 30),
             {"etiqueta": "ET-1123-00603", "tipo": "QB", "producto": "ROSA", "tallos": 125, "peso_bruto_kg": 9.4},
             201, None),
            # 8: 16:10 COT (21:10 UTC) -> 409 CUPO_EXCEDIDO (proyectado 387.5 > 375)
            ("912-40017356", "tok-cf-01", datetime(2026, 11, 23, 21, 10),
             {"etiqueta": "ET-1123-00641", "tipo": "HB", "producto": "ROSA", "tallos": 250, "peso_bruto_kg": 16.4},
             409, "CUPO_EXCEDIDO"),
        ]

        for numero, token, dt_utc, payload, expected_status, expected_motivo in casos:
            resp = self._post_box(numero, token, payload, dt_utc)
            self.assertEqual(resp.status_code, expected_status, payload["etiqueta"])
            body = resp.json()
            if expected_motivo:
                self.assertEqual(body["motivo"], expected_motivo)

        resumen_g2 = self._get_guia(
            "912-40017356", "tok-cf-01", datetime(2026, 11, 23, 21, 15)
        ).json()
        self.assertEqual(resumen_g2["peso_cobrable_kg"], 375.0)
        self.assertEqual(resumen_g2["disponible_kg"], 0.0)
        self.assertEqual(resumen_g2["cajas"], 23)  # 18 iniciales + 5 aceptadas

    def test_02_borde_corte_exacto(self):
        """Verifica que now == corte (04:15:00 COT) cierra la guía y un segundo antes la acepta."""
        corte_exacto = datetime(2026, 11, 23, 9, 15, 0)
        un_segundo_antes = datetime(2026, 11, 23, 9, 14, 59)

        # En el segundo exacto del corte: estado CERRADA y POST 409
        get_corte = self._get_guia("912-40017402", "tok-cf-01", corte_exacto).json()
        self.assertEqual(get_corte["estado"], "CERRADA")

        resp_cerrada = self._post_box(
            "912-40017402",
            "tok-cf-01",
            {"etiqueta": "ET-1123-09001", "tipo": "QB", "producto": "ROSA", "tallos": 50, "peso_bruto_kg": 2.0},
            corte_exacto,
        )
        self.assertEqual(resp_cerrada.status_code, 409)
        self.assertEqual(resp_cerrada.json()["motivo"], "GUIA_CERRADA")

        # Un segundo antes del corte: ABIERTA y POST 201
        resp_abierta = self._post_box(
            "912-40017402",
            "tok-cf-01",
            {"etiqueta": "ET-1123-09002", "tipo": "QB", "producto": "ROSA", "tallos": 50, "peso_bruto_kg": 2.0},
            un_segundo_antes,
        )
        self.assertEqual(resp_abierta.status_code, 201)

    def test_03_bordes_validacion_campos(self):
        """Valida bordes de peso (0, 0.1, 40, 40.1, 17.25), tallos (0, 1, 600, 601) y etiqueta."""
        dt = datetime(2026, 11, 23, 18, 0)
        base = {"tipo": "QB", "producto": "ROSA", "tallos": 100, "peso_bruto_kg": 5.0}

        # Casos inválidos (400)
        invalidos = [
            ({**base, "etiqueta": "ET-1123-08001", "peso_bruto_kg": 0}, "peso_bruto_kg"),
            ({**base, "etiqueta": "ET-1123-08002", "peso_bruto_kg": 40.1}, "peso_bruto_kg"),
            ({**base, "etiqueta": "ET-1123-08003", "peso_bruto_kg": 17.25}, "peso_bruto_kg"),
            ({**base, "etiqueta": "ET-1123-08004", "tallos": 0}, "tallos"),
            ({**base, "etiqueta": "ET-1123-08005", "tallos": 601}, "tallos"),
            ({**base, "etiqueta": "MAL-FORMATO"}, "etiqueta"),
        ]
        for payload, campo in invalidos:
            resp = self._post_box("912-40017356", "tok-cf-01", payload, dt)
            self._assert_validation_error(resp, campo)

        # Casos borde válidos (201): peso 0.1 y 40; tallos 1 y 600
        validos = [
            {**base, "etiqueta": "ET-1123-08101", "peso_bruto_kg": 0.1, "tallos": 1},
            {**base, "etiqueta": "ET-1123-08102", "peso_bruto_kg": 40, "tallos": 600},
        ]
        for payload in validos:
            resp = self._post_box("912-40017356", "tok-cf-01", payload, dt)
            self.assertEqual(resp.status_code, 201, payload["etiqueta"])

    def test_04_seguridad_codigos_y_aislamiento_roles(self):
        """Verifica 401, 403, 404 y que solo COMERCIAL reciba cliente, tarifa y flete."""
        dt = datetime(2026, 11, 23, 18, 0)
        payload = {
            "etiqueta": "ET-1123-07001", "tipo": "QB",
            "producto": "CLAVEL", "tallos": 100, "peso_bruto_kg": 5.0,
        }

        # 401 sin token / token inválido
        self.assertEqual(self._get_guia("912-40017356", None).status_code, 401)
        self.assertEqual(self._post_box("912-40017356", "tok-falso", payload, dt).status_code, 401)

        # 403 COMERCIAL intentando registrar caja
        self.assertEqual(self._post_box("912-40017356", "tok-comercial", payload, dt).status_code, 403)

        # 404 guía inexistente en GET y POST
        self.assertEqual(self._get_guia("912-99999999", "tok-cf-01").status_code, 404)
        self.assertEqual(self._post_box("912-99999999", "tok-cf-01", payload, dt).status_code, 404)

        # Aislamiento de datos comerciales
        res_op = self._get_guia("912-40017356", "tok-cf-01", dt).json()
        for campo_sensible in ("cliente", "tarifa_usd_kg", "flete_usd"):
            self.assertNotIn(campo_sensible, res_op)

        res_com = self._get_guia("912-40017356", "tok-comercial", dt).json()
        self.assertEqual(res_com["cliente"], "Petalgate Distributors Inc.")
        self.assertEqual(res_com["tarifa_usd_kg"], 2.35)
        self.assertEqual(res_com["flete_usd"], round(res_com["peso_cobrable_kg"] * 2.35, 2))

    def test_05_idempotencia_y_etiqueta_duplicada(self):
        """Verifica reintento idempotente (201 sin duplicar) y conflicto con otros datos (409)."""
        dt = datetime(2026, 11, 23, 18, 0)
        payload = {
            "etiqueta": "ET-1123-06001", "tipo": "HB",
            "producto": "ROSA", "tallos": 200, "peso_bruto_kg": 12.5,
        }

        r1 = self._post_box("912-40017356", "tok-cf-01", payload, dt)
        self.assertEqual(r1.status_code, 201)

        # Reintento idéntico -> 201 con mismo ID y sin sumar al contador
        r2 = self._post_box("912-40017356", "tok-cf-01", payload, dt)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r1.json()["id"], r2.json()["id"])

        resumen = self._get_guia("912-40017356", "tok-cf-01", dt).json()
        self.assertEqual(resumen["cajas"], 19)  # 18 iniciales + 1 (no 2)

        # Misma etiqueta con peso distinto -> 409 ETIQUETA_DUPLICADA
        payload_distinto = {**payload, "peso_bruto_kg": 14.0}
        r3 = self._post_box("912-40017356", "tok-cf-01", payload_distinto, dt)
        self.assertEqual(r3.status_code, 409)
        self.assertEqual(r3.json()["motivo"], "ETIQUETA_DUPLICADA")

    def test_06_inmutabilidad_write_y_unlink(self):
        """Verifica que no se pueda modificar ni eliminar ninguna caja registrada."""
        caja = self.env["flores.caja"].search([], limit=1)
        self.assertTrue(caja)

        with self.assertRaises(UserError):
            caja.write({"tallos": 10})

        with self.assertRaises(UserError):
            caja.unlink()
