from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from zoneinfo import ZoneInfo

from psycopg2 import errors as pg_errors

from odoo import api, fields, models

BOGOTA_TZ = ZoneInfo("America/Bogota")

BOX_SPECS = {
    "QB": {"vol_kg": Decimal("6.25"), "fulls": Decimal("0.25")},
    "HB": {"vol_kg": Decimal("12.50"), "fulls": Decimal("0.50")},
    "FB": {"vol_kg": Decimal("25.00"), "fulls": Decimal("1.00")},
}


class FloresGuia(models.Model):
    _name = "flores.guia"
    _description = "Guía aérea de exportación"

    numero = fields.Char(required=True, index=True)
    vuelo = fields.Char(required=True)
    salida = fields.Datetime(required=True)
    cupo_kg = fields.Float(required=True, digits=(10, 2))
    marcacion = fields.Char(required=True)
    cliente = fields.Char(required=True)
    tarifa_usd_kg = fields.Float(required=True, digits=(10, 2))

    cajas_count = fields.Integer(default=0, readonly=True)
    fulls_total = fields.Float(default=0.0, digits=(10, 2), readonly=True)
    peso_bruto_total = fields.Float(default=0.0, digits=(10, 2), readonly=True)
    peso_volumetrico_total = fields.Float(default=0.0, digits=(10, 2), readonly=True)

    caja_ids = fields.One2many("flores.caja", "guia_id", string="Cajas")

    _sql_constraints = [
        ("numero_unique", "unique(numero)", "El número de guía debe ser único."),
    ]

    @api.model
    def _get_current_utc_datetime(self):
        """Punto único de lectura del reloj UTC para facilitar mocking en pruebas."""
        return fields.Datetime.now()

    @staticmethod
    def _calc_chargeable_kg(bruto_kg, vol_kg):
        """Calcula el mayor entre bruto y volumétrico redondeado al 0.5 kg superior."""
        mayor = max(Decimal(str(bruto_kg)), Decimal(str(vol_kg)))
        return float(
            (mayor * Decimal("2")).to_integral_value(rounding=ROUND_CEILING)
            / Decimal("2")
        )

    def _get_corte_utc(self):
        """Retorna el instante exacto de corte (4 horas antes de la salida)."""
        self.ensure_one()
        return self.salida - timedelta(hours=4)

    def _format_bogota_iso(self, dt_utc):
        """Convierte un datetime UTC naive de Odoo a ISO-8601 en America/Bogota."""
        return dt_utc.replace(tzinfo=ZoneInfo("UTC")).astimezone(BOGOTA_TZ).isoformat()

    def _lock_row(self):
        """Bloquea la fila de la guía en PostgreSQL e invalida caché de acumuladores."""
        self.ensure_one()
        self.env.cr.execute(
            "SELECT id FROM flores_guia WHERE id = %s FOR UPDATE", (self.id,)
        )
        self.invalidate_recordset(
            [
                "cajas_count",
                "fulls_total",
                "peso_bruto_total",
                "peso_volumetrico_total",
            ]
        )

    def _calculate_projected_metrics(self, payload):
        """Calcula el peso cobrable proyectado y el disponible actual de la guía."""
        spec = BOX_SPECS[payload["tipo"]]
        nuevo_bruto = Decimal(str(self.peso_bruto_total)) + Decimal(
            str(payload["peso_bruto_kg"])
        )
        nuevo_vol = Decimal(str(self.peso_volumetrico_total)) + spec["vol_kg"]
        cobrable_proyectado = self._calc_chargeable_kg(nuevo_bruto, nuevo_vol)
        cobrable_actual = self._calc_chargeable_kg(
            self.peso_bruto_total, self.peso_volumetrico_total
        )
        disponible = round(max(0.0, self.cupo_kg - cobrable_actual), 2)
        return cobrable_proyectado, disponible

    def _build_conflict_payload(self, motivo, mensaje, payload, now_utc, rol):
        """Construye la estructura estándar de respuesta HTTP 409."""
        cobrable_proyectado, disponible = self._calculate_projected_metrics(payload)
        return {
            "motivo": motivo,
            "mensaje": mensaje,
            "cobrable_con_caja_kg": cobrable_proyectado,
            "disponible_kg": disponible,
            "resumen": self._build_resumen_dict(rol, now_utc),
        }

    def _build_resumen_dict(self, rol, now_utc=None):
        """Construye el Resumen de la guía aislando datos comerciales por rol."""
        self.ensure_one()
        now_utc = now_utc or self._get_current_utc_datetime()
        corte_utc = self._get_corte_utc()
        estado = "CERRADA" if now_utc >= corte_utc else "ABIERTA"
        cobrable = self._calc_chargeable_kg(
            self.peso_bruto_total, self.peso_volumetrico_total
        )
        disponible = round(max(0.0, self.cupo_kg - cobrable), 2)

        ultimas = self.env["flores.caja"].search(
            [("guia_id", "=", self.id)],
            order="registrado_en desc, id desc",
            limit=20,
        )

        resumen = {
            "numero": self.numero,
            "vuelo": self.vuelo,
            "salida": self._format_bogota_iso(self.salida),
            "corte": self._format_bogota_iso(corte_utc),
            "estado": estado,
            "marcacion": self.marcacion,
            "cupo_kg": self.cupo_kg,
            "cajas": self.cajas_count,
            "fulls": round(self.fulls_total, 2),
            "peso_bruto_kg": round(self.peso_bruto_total, 2),
            "peso_volumetrico_kg": round(self.peso_volumetrico_total, 2),
            "peso_cobrable_kg": cobrable,
            "disponible_kg": disponible,
            "ultimas_cajas": [c._to_api_dict() for c in ultimas],
        }

        if rol == "COMERCIAL":
            resumen.update(
                {
                    "cliente": self.cliente,
                    "tarifa_usd_kg": self.tarifa_usd_kg,
                    "flete_usd": round(cobrable * self.tarifa_usd_kg, 2),
                }
            )
        return resumen

    def register_box_orchestrator(self, payload, actor_info):
        """
        Orquestador transaccional para registrar una caja en la guía.

        Delega en sub-métodos especializados: bloqueo pesimista, verificación de
        idempotencia global, validación de corte/cupo y persistencia atómica con savepoint.
        """
        self.ensure_one()
        self._lock_row()
        now_utc = self._get_current_utc_datetime()

        idemp_result = self._resolve_global_idempotency(
            payload, now_utc, actor_info["rol"]
        )
        if idemp_result:
            return idemp_result

        conflict = self._validate_business_rules(
            payload, now_utc, actor_info["rol"]
        )
        if conflict:
            return 409, conflict

        return self._persist_box_safely(payload, actor_info, now_utc)

    def _is_same_box_payload(self, existing, payload):
        """Determina si una caja existente coincide exactamente con el payload entrante."""
        return (
            existing.guia_id.id == self.id
            and existing.tipo == payload["tipo"]
            and existing.producto == payload["producto"]
            and existing.tallos == payload["tallos"]
            and Decimal(str(existing.peso_bruto_kg))
            == Decimal(str(payload["peso_bruto_kg"]))
        )

    def _resolve_global_idempotency(self, payload, now_utc, rol):
        """Verifica unicidad global de la etiqueta y resuelve reintentos vs conflictos."""
        existing = self.env["flores.caja"].search(
            [("etiqueta", "=", payload["etiqueta"])], limit=1
        )
        if not existing:
            return None

        if self._is_same_box_payload(existing, payload):
            return 201, existing._to_api_dict()

        mensaje = (
            f"La etiqueta {payload['etiqueta']} ya fue registrada "
            f"en la guía {existing.guia_id.numero} con otros datos."
        )
        return 409, self._build_conflict_payload(
            "ETIQUETA_DUPLICADA", mensaje, payload, now_utc, rol
        )

    def _validate_business_rules(self, payload, now_utc, rol):
        """Valida hora de corte y cupo cobrable proyectado."""
        if now_utc >= self._get_corte_utc():
            return self._build_conflict_payload(
                "GUIA_CERRADA",
                "La guía superó la hora de corte y no admite más cajas.",
                payload,
                now_utc,
                rol,
            )

        cobrable_proyectado, _ = self._calculate_projected_metrics(payload)
        if cobrable_proyectado > self.cupo_kg:
            return self._build_conflict_payload(
                "CUPO_EXCEDIDO",
                "La caja excede el cupo cobrable reservado en el vuelo.",
                payload,
                now_utc,
                rol,
            )
        return None

    def _persist_box_safely(self, payload, actor_info, now_utc):
        """Persiste la caja dentro de un savepoint capturando colisiones concurrentes."""
        try:
            with self.env.cr.savepoint():
                caja = self._create_box_and_update_totals(
                    payload, actor_info, now_utc
                )
            return 201, caja._to_api_dict()
        except pg_errors.UniqueViolation:
            # Colisión concurrente de la misma etiqueta desde otra guía
            return 409, self._build_conflict_payload(
                "ETIQUETA_DUPLICADA",
                f"La etiqueta {payload['etiqueta']} fue registrada simultáneamente en otra petición.",
                payload,
                now_utc,
                actor_info["rol"],
            )

    def _create_box_and_update_totals(self, payload, actor_info, now_utc):
        """Inserta la caja y actualiza los acumuladores O(1) de la guía."""
        spec = BOX_SPECS[payload["tipo"]]
        caja = self.env["flores.caja"].create(
            {
                "guia_id": self.id,
                "etiqueta": payload["etiqueta"],
                "tipo": payload["tipo"],
                "producto": payload["producto"],
                "tallos": payload["tallos"],
                "peso_bruto_kg": payload["peso_bruto_kg"],
                "peso_volumetrico_kg": float(spec["vol_kg"]),
                "tableta": actor_info["tableta"],
                "registrado_por": actor_info["usuario"],
                "registrado_en": now_utc,
            }
        )
        self.write(
            {
                "cajas_count": self.cajas_count + 1,
                "fulls_total": float(
                    Decimal(str(self.fulls_total)) + spec["fulls"]
                ),
                "peso_bruto_total": float(
                    Decimal(str(self.peso_bruto_total))
                    + Decimal(str(payload["peso_bruto_kg"]))
                ),
                "peso_volumetrico_total": float(
                    Decimal(str(self.peso_volumetrico_total)) + spec["vol_kg"]
                ),
            }
        )
        return caja
