import json

from odoo import http
from odoo.http import request


class FloresWebUiController(http.Controller):

    @http.route("/cuarto-frio", type="http", auth="none", methods=["GET"])
    def cuarto_frio_page(self, **kwargs):
        """Renderiza la pantalla del cuarto frío inyectando solo metadatos no sensibles."""
        guias = request.env["flores.guia"].sudo().search([], order="salida asc")
        guias_publicas = [
            {
                "numero": g.numero,
                "vuelo": g.vuelo,
                "marcacion": g.marcacion,
            }
            for g in guias
        ]
        response = request.render(
            "flores_cuarto_frio.cuarto_frio_page",
            {"guias_json": json.dumps(guias_publicas, ensure_ascii=False)},
        )
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        return response
