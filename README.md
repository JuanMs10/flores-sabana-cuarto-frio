# Flores de la Sabana · Registro de cajas en guías aéreas (DS-FS-20261120-ycki)

Corte vertical en **Odoo 18 + PostgreSQL 15** para registrar cajas del cuarto frío de Funza en una
guía aérea sin exceder su cupo.

| Documento | Contenido |
|---|---|
| [DECISIONES.md](DECISIONES.md) | Supuestos, decisiones con sus alternativas, qué se probó y qué no |
| [INCIDENTE.md](INCIDENTE.md) | Análisis de la guía 912-40011873 (6 de mayo de 2026): hipótesis, evidencia y causa raíz |
| [RIESGOS.md](RIESGOS.md) | Riesgos técnicos con probabilidad, impacto y mitigación |
| [GUIA-EXTENSION.md](GUIA-EXTENSION.md) | Paso a paso para agregar el retiro de cajas por calidad (Comercial) |

## Requisitos

Solo **Docker** con **Compose v2**. Puertos por defecto: Odoo `8090`, PostgreSQL `127.0.0.1:5440`
(configurables en `.env`).

## Instalar y ejecutar

```bash
cp .env.example .env
docker compose up -d --wait
```

- Pantalla del cuarto frío: <http://localhost:8090/cuarto-frio> (pensada para 1280 × 800).
- Odoo: <http://localhost:8090> (base `flores`, usuario `admin` / `admin`).
- Registros: `docker compose logs -f odoo`.
- Volver a empezar: `docker compose down -v && docker compose up -d --wait`.

Las guías de ejemplo salen el 23 de noviembre de 2026; después de su corte aparecen como CERRADAS.

## Probar

```bash
./scripts/run_all_tests.sh
```

| Paso | Qué verifica | Dónde |
|---|---|---|
| 1. Servidor | 8 cajas de ejemplo en orden, bordes, 401/403/404/400/409, idempotencia, roles, inmutabilidad | `addons/flores_cuarto_frio/tests/` (base efímera `flores_test`) |
| 2. Cliente | Chromium (Chrome/Edge) y Firefox a 1280 × 800: axe-core WCAG 2.2 AA, validación por campo, precálculo de cupo, corte de Wi-Fi sin duplicar, aislamiento comercial | `e2e/` (Playwright, base efímera `flores_e2e` con guías de `scripts/seed_e2e.py`) |

Informe HTML de Playwright en `e2e/reporte/`.
