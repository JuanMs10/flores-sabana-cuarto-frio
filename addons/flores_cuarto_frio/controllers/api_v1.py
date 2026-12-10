import json
import re
from decimal import Decimal, InvalidOperation

from odoo import http
from odoo.http import Response, request

ETIQUETA_RE = re.compile(r"^ET-\d{4}-\d{5}$")
TIPOS_VALIDOS = {"QB", "HB", "FB"}
PRODUCTOS_VALIDOS = {"ROSA", "CLAVEL", "HORTENSIA", "ALSTROEMERIA"}

DEMO_TOKENS = {
    "tok-cf-01": {"usuario": "op_carlos", "rol": "OPERARIO_CF", "tableta": "CF-01"},
    "tok-cf-02": {"usuario": "op_maria", "rol": "OPERARIO_CF", "tableta": "CF-02"},
    "tok-cf-03": {"usuario": "op_luis", "rol": "OPERARIO_CF", "tableta": "CF-03"},
    "tok-cf-04": {"usuario": "op_ana", "rol": "OPERARIO_CF", "tableta": "CF-04"},
    "tok-cf-05": {"usuario": "op_diego", "rol": "OPERARIO_CF", "tableta": "CF-05"},
    "tok-cf-06": {"usuario": "op_sofia", "rol": "OPERARIO_CF", "tableta": "CF-06"},
    "tok-comercial": {"usuario": "com_elena", "rol": "COMERCIAL", "tableta": None},
}


class FloresApiV1Controller(http.Controller):

    def _json_response(self, data, status=200):
        """Construye respuesta JSON con cabeceras anti-caché para tabletas compartidas."""
        return Response(
            json.dumps(data, ensure_ascii=False),
            status=status,
            headers=[
                ("Content-Type", "application/json; charset=utf-8"),
                ("Cache-Control", "no-store, no-cache, must-revalidate"),
                ("Pragma", "no-cache"),
                ("Vary", "Authorization"),
            ],
        )

    def _authenticate(self):
        """Extrae y valida el token Bearer del encabezado Authorization."""
        auth_header = request.httprequest.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return None
        token = auth_header.split(" ", 1)[1].strip()
        return DEMO_TOKENS.get(token)

    def _parse_json_body(self):
        """Decodifica el cuerpo JSON de la petición entrante."""
        try:
            return json.loads(request.httprequest.data.decode("utf-8")), None
        except (ValueError, UnicodeDecodeError):
            return None, [{"campo": "body", "mensaje": "JSON inválido."}]

    def _validate_box_payload(self, data):
        """Orquestador de validación de campos de entrada del contrato POST."""
        if not isinstance(data, dict):
            return [{"campo": "body", "mensaje": "El cuerpo debe ser un objeto JSON."}]

        errores = []
        self._validate_catalog_fields(data, errores)
        self._validate_tallos(data.get("tallos"), errores)
        self._validate_peso_bruto(data.get("peso_bruto_kg"), errores)
        return errores

    def _validate_catalog_fields(self, data, errores):
        """Valida etiqueta, tipo de caja y producto."""
        etiqueta = data.get("etiqueta")
        if not isinstance(etiqueta, str) or not ETIQUETA_RE.match(etiqueta):
            errores.append(
                {"campo": "etiqueta", "mensaje": "Debe cumplir formato ET-MMDD-NNNNN."}
            )
        if data.get("tipo") not in TIPOS_VALIDOS:
            errores.append({"campo": "tipo", "mensaje": "Debe ser QB, HB o FB."})
        if data.get("producto") not in PRODUCTOS_VALIDOS:
            errores.append(
                {
                    "campo": "producto",
                    "mensaje": "Debe ser ROSA, CLAVEL, HORTENSIA o ALSTROEMERIA.",
                }
            )

    def _validate_tallos(self, tallos, errores):
        """Valida que tallos sea un entero entre 1 y 600."""
        if isinstance(tallos, bool) or not isinstance(tallos, int) or not (1 <= tallos <= 600):
            errores.append(
                {"campo": "tallos", "mensaje": "Debe ser un entero entre 1 y 600."}
            )

    def _validate_peso_bruto(self, peso, errores):
        """Valida que peso_bruto_kg sea mayor a 0, hasta 40 y con máximo un decimal."""
        if isinstance(peso, bool) or not isinstance(peso, (int, float)):
            errores.append({"campo": "peso_bruto_kg", "mensaje": "Debe ser numérico."})
            return
        try:
            dec = Decimal(str(peso))
        except InvalidOperation:
            errores.append(
                {"campo": "peso_bruto_kg", "mensaje": "Valor decimal inválido."}
            )
            return

        if dec <= Decimal("0") or dec > Decimal("40"):
            errores.append(
                {"campo": "peso_bruto_kg", "mensaje": "Debe ser mayor que 0 y hasta 40."}
            )
        elif dec.as_tuple().exponent < -1:
            errores.append(
                {"campo": "peso_bruto_kg", "mensaje": "Máximo un decimal permitido."}
            )

    @http.route(
        "/api/v1/guias/<string:numero>",
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def get_guia(self, numero, **kwargs):
        """Orquestador GET: autentica, busca la guía y retorna el Resumen según rol."""
        actor = self._authenticate()
        if not actor:
            return self._json_response({"mensaje": "No autenticado."}, status=401)

        guia = request.env["flores.guia"].sudo().search(
            [("numero", "=", numero)], limit=1
        )
        if not guia:
            return self._json_response({"mensaje": "La guía no existe."}, status=404)

        return self._json_response(guia._build_resumen_dict(actor["rol"]), status=200)

    @http.route(
        "/api/v1/guias/<string:numero>/cajas",
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
        readonly=False,
    )
    def post_caja(self, numero, **kwargs):
        """Orquestador POST: autentica OPERARIO_CF, valida payload y delega registro."""
        actor = self._authenticate()
        if not actor:
            return self._json_response({"mensaje": "No autenticado."}, status=401)
        if actor["rol"] != "OPERARIO_CF":
            return self._json_response(
                {"mensaje": "El rol no puede registrar cajas."}, status=403
            )

        payload, parse_errors = self._parse_json_body()
        if parse_errors:
            return self._json_response({"errores": parse_errors}, status=400)

        errores = self._validate_box_payload(payload)
        if errores:
            return self._json_response({"errores": errores}, status=400)

        guia = request.env["flores.guia"].sudo().search(
            [("numero", "=", numero)], limit=1
        )
        if not guia:
            return self._json_response({"mensaje": "La guía no existe."}, status=404)

        status_code, body = guia.register_box_orchestrator(payload, actor)
        return self._json_response(body, status=status_code)
