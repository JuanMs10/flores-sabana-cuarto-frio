from zoneinfo import ZoneInfo

from odoo import fields, models

BOGOTA_TZ = ZoneInfo("America/Bogota")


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

    def _format_bogota_iso(self, dt_utc):
        """Convierte un datetime UTC naive de Odoo a ISO-8601 en America/Bogota."""
        return dt_utc.replace(tzinfo=ZoneInfo("UTC")).astimezone(BOGOTA_TZ).isoformat()
