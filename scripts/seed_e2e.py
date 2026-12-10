# Crea las guías abiertas que usan las pruebas e2e. Se ejecuta con `odoo shell` (ver run_all_tests.sh).
# Las guías de 4.1 salen el 23-nov-2026 y ya están cerradas, por eso estas salen mañana.
from datetime import timedelta

from odoo import fields

Guia = env["flores.guia"]
salida = fields.Datetime.now() + timedelta(days=1)
actor = {"usuario": "seed_e2e", "rol": "OPERARIO_CF", "tableta": "CF-01"}

GUIAS = [
    # Réplica de 912-40017356 (12 HB de 16,3 kg y 6 FB de 13,5 kg): disponible 75,0 kg.
    ("912-40090001", "AS900", [("HB", "ROSA", 200, 16.3, 12), ("FB", "HORTENSIA", 60, 13.5, 6)]),
    # Vacía: recibe las cajas que registran las pruebas.
    ("912-40090002", "AS901", []),
]

seq = 1
for numero, vuelo, cajas in GUIAS:
    if Guia.search([("numero", "=", numero)]):
        continue
    guia = Guia.create({
        "numero": numero,
        "vuelo": vuelo,
        "salida": salida,
        "cupo_kg": 375.0,
        "marcacion": "MKT-07",
        "cliente": "Petalgate Distributors Inc.",
        "tarifa_usd_kg": 2.35,
    })
    for tipo, producto, tallos, peso, cantidad in cajas:
        for _ in range(cantidad):
            guia.register_box_orchestrator(
                {"etiqueta": f"ET-1231-9{seq:04d}", "tipo": tipo, "producto": producto,
                 "tallos": tallos, "peso_bruto_kg": peso},
                actor,
            )
            seq += 1

env.cr.commit()
print("Guías e2e listas:", Guia.search([("numero", "like", "912-4009")]).mapped("numero"))
