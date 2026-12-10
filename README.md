# Flores de la Sabana · Registro de cajas en guías aéreas (DS-FS-20261120-ycki)

Corte vertical en **Odoo 18 + PostgreSQL 15** para registrar cajas del cuarto frío de Funza en una
guía aérea sin exceder su cupo.

## Requisitos

Solo **Docker** con **Compose v2**. Puertos por defecto: Odoo `8090`, PostgreSQL `127.0.0.1:5440`
(configurables en `.env`).

## Instalar y ejecutar

```bash
cp .env.example .env
docker compose up -d --wait
```

- Odoo: <http://localhost:8090> (base `flores`, usuario `admin` / `admin`).
- Registros: `docker compose logs -f odoo`.
- Volver a empezar: `docker compose down -v && docker compose up -d --wait`.

## Probar

```bash
./scripts/run_all_tests.sh
