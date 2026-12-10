#!/usr/bin/env bash
# Ejecuta todas las verificaciones con un solo comando: ./scripts/run_all_tests.sh
# Requiere solo Docker con Compose v2. Termina con código distinto de 0 si algo falla.
set -euo pipefail
cd "$(dirname "$0")/.."
export HOST_UID="$(id -u)" HOST_GID="$(id -g)"

echo "==> Levantando PostgreSQL"
docker compose up -d --wait db

echo "==> [1/2] Servidor: pruebas de Odoo 18 (HttpCase) sobre la base efímera flores_test"
docker compose exec -T db dropdb -U odoo --if-exists flores_test
docker compose --profile tests run --rm odoo-tests
docker compose exec -T db dropdb -U odoo --if-exists flores_test

echo "==> [2/2] Cliente: Playwright + axe-core (Chromium y Firefox) sobre la base efímera flores_e2e"
docker compose --profile tests stop odoo-e2e
docker compose exec -T db dropdb -U odoo --if-exists flores_e2e
docker compose --profile tests up -d --wait odoo-e2e
docker compose --profile tests exec -T odoo-e2e odoo shell -d flores_e2e --no-http --log-level=warn \
    < scripts/seed_e2e.py
docker compose --profile tests run --rm e2e
docker compose --profile tests stop odoo-e2e

echo "==> Todas las pruebas pasaron."
