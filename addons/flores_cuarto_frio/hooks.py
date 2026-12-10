from datetime import datetime
from unittest.mock import patch

SEED_DATA = [
    {
        "vals": {
            "numero": "912-40017402",
            "vuelo": "AS806",
            "salida": "2026-11-23 13:15:00",  # 08:15 COT
            "cupo_kg": 250.0,
            "marcacion": "MKT-03",
            "cliente": "Bloom Harbor Imports LLC",
            "tarifa_usd_kg": 2.10,
        },
        "cajas": [("HB", "ROSA", 200, 16.9, 14)],
    },
    {
        "vals": {
            "numero": "912-40017356",
            "vuelo": "AS812",
            "salida": "2026-11-24 03:40:00",  # 22:40 COT
            "cupo_kg": 375.0,
            "marcacion": "MKT-07",
            "cliente": "Petalgate Distributors Inc.",
            "tarifa_usd_kg": 2.35,
        },
        "cajas": [
            ("HB", "ROSA", 200, 16.3, 12),
            ("FB", "HORTENSIA", 60, 13.5, 6),
        ],
    },
]


def _seed_single_guia(env, entry, guia_idx):
    """Crea una guía y registra sus cajas iniciales de forma idempotente."""
    Guia = env["flores.guia"].sudo()
    if Guia.search([("numero", "=", entry["vals"]["numero"])], limit=1):
        return

    guia = Guia.create(entry["vals"])
    actor = {"usuario": "seed_inicial", "rol": "OPERARIO_CF", "tableta": "CF-01"}
    seq = 1
    seed_dt = datetime(2026, 11, 23, 6, 0, 0)  # 01:00 COT (ambas guías abiertas)

    with patch.object(type(guia), "_get_current_utc_datetime", return_value=seed_dt):
        for tipo, producto, tallos, peso, cantidad in entry["cajas"]:
            for _ in range(cantidad):
                guia.register_box_orchestrator(
                    {
                        "etiqueta": f"ET-1122-{guia_idx:02d}{seq:03d}",
                        "tipo": tipo,
                        "producto": producto,
                        "tallos": tallos,
                        "peso_bruto_kg": peso,
                    },
                    actor,
                )
                seq += 1


def post_init_hook(env):
    """Orquestador de carga inicial de guías y cajas de ejemplo al instalar el módulo."""
    for idx, entry in enumerate(SEED_DATA, start=1):
        _seed_single_guia(env, entry, idx)
