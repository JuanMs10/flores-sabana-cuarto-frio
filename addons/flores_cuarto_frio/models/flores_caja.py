from odoo import fields, models
from odoo.exceptions import UserError


class FloresCaja(models.Model):
    _name = "flores.caja"
    _description = "Caja registrada en cuarto frio"
    _order = "registrado_en desc, id desc"

    guia_id = fields.Many2one(
        "flores.guia", required=True, ondelete="restrict", index=True
    )
    etiqueta = fields.Char(required=True, index=True)
    tipo = fields.Selection(
        [("QB", "QB"), ("HB", "HB"), ("FB", "FB")], required=True
    )
    producto = fields.Selection(
        [
            ("ROSA", "ROSA"),
            ("CLAVEL", "CLAVEL"),
            ("HORTENSIA", "HORTENSIA"),
            ("ALSTROEMERIA", "ALSTROEMERIA"),
        ],
        required=True,
    )
    tallos = fields.Integer(required=True)
    peso_bruto_kg = fields.Float(required=True, digits=(10, 1))
    peso_volumetrico_kg = fields.Float(required=True, digits=(10, 2))
    tableta = fields.Char(required=True)
    registrado_por = fields.Char(required=True)
    registrado_en = fields.Datetime(required=True, default=fields.Datetime.now)

    _sql_constraints = [
        (
            "etiqueta_unique",
            "UNIQUE(etiqueta)",
            "La etiqueta ya existe en el sistema.",
        ),
    ]

    def init(self):
        """Crea el inidice compuesto para optimizar la lectura de las ultimas 20 cajas."""
        super().init()
        self.env.cr.execute(
            """
            CREATE INDEX IF NOT EXISTS flores_caja_guia_recientes_idx
            ON flores_caja (guia_id, registrado_en DESC, id DESC)
            """
        )

    def write(self, vals):
        """Impide la modificación de cajas registradas para garantizar trazabilidad."""
        raise UserError(
            "Las cajas registradas son inmutables y no pueden modificarse."
        )

    def unlink(self):
        """Impide la eliminación de cajas registradas para garantizar trazabilidad."""
        raise UserError(
            "Las cajas registradas no pueden eliminarse por política de trazabilidad."
        )

    def _to_api_dict(self):
        """Serializa la caja según el contrato de la API v1."""
        self.ensure_one()
        return {
            "id": str(self.id),
            "etiqueta": self.etiqueta,
            "guia": self.guia_id.numero,
            "tipo": self.tipo,
            "producto": self.producto,
            "tallos": self.tallos,
            "peso_bruto_kg": self.peso_bruto_kg,
            "peso_volumetrico_kg": self.peso_volumetrico_kg,
            "tableta": self.tableta,
            "registrado_por": self.registrado_por,
            "registrado_en": self.guia_id._format_bogota_iso(self.registrado_en),
        }
