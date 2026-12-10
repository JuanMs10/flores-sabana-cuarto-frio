#!/usr/bin/env bash
# Ejecuta todas las verificaciones con un solo comando: ./scripts/run_all_tests.sh
# Requiere solo Docker con Compose v2. Termina con código distinto de 0 si algo falla.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> Levantando PostgreSQL"
docker compose up -d --wait db

echo "==> [1/1] Servidor: pruebas de Odoo 18 (HttpCase) sobre la base efímera flores_test"
docker compose exec -T db dropdb -U odoo --if-exists flores_test
docker compose --profile tests run --rm odoo-tests
docker compose exec -T db dropdb -U odoo --if-exists flores_test

echo "==> Todas las pruebas pasaron."
