#!/usr/bin/env bash
# Deploy de produccion desde el clon separado, por tag. Nunca desde el arbol de desarrollo.
# Uso: ./scripts/deploy.sh <tag>      (ej: ./scripts/deploy.sh v2026.12.20-prod)
# Pasos: backup -> checkout del tag -> build -> migrate -> up --wait -> verificacion de punta a punta.
set -Eeuo pipefail

REPO_DIR="${REPO_DIR:-/opt/ssi-prod}"
COMPOSE_FILE="$REPO_DIR/docker-compose.prod.yml"
ENV_FILE="$REPO_DIR/.env.prod"
TAG="${1:?Uso: $0 <tag>   (ej: v2026.12.20-prod)}"

cd "$REPO_DIR"
[ -f "$ENV_FILE" ] || { echo "Falta $ENV_FILE" >&2; exit 1; }
dc() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }

PREV=$(git describe --tags --exact-match 2> /dev/null || git rev-parse --short HEAD)
fallo() {
  echo >&2
  echo "DEPLOY FALLO. Version anterior: $PREV" >&2
  echo " - Si NO hubo migraciones nuevas: ./scripts/deploy.sh $PREV" >&2
  echo " - Si hubo migraciones nuevas: restaurar el backup del paso 1 (los downgrade de datos no existen)." >&2
}
trap fallo ERR

echo "==> 1/6 Backup"
# Primer deploy: sin contenedor ni volumen de la base no hay nada que respaldar.
# En cualquier otro caso el backup es obligatorio: si falla (por ejemplo, base caida), el deploy se corta.
DB_VOLUME="${DB_VOLUME:-ssi-prod_db_data}"
if [ -z "$(dc ps -a -q db)" ] && [ -z "$(docker volume ls -q --filter "name=^${DB_VOLUME}\$")" ]; then
  echo "AVISO: primer deploy (no hay contenedor ni volumen de la base): se omite el backup." >&2
else
  "$REPO_DIR/scripts/backup.sh"
fi

echo "==> 2/6 Checkout $TAG"
git fetch --tags --prune
git checkout "$TAG"

echo "==> 3/6 Build backend y frontend"
dc build backend frontend frontend-new

echo "==> 4/6 Migrate (alembic + seed)"
dc run --rm migrate

echo "==> 5/6 Levantar (espera a que queden healthy)"
dc up -d --wait backend frontend frontend-new

echo "==> 6/6 Verificacion de punta a punta (frontend -> /api/ -> backend)"
dc exec -T frontend wget -q -O /dev/null http://127.0.0.1/health
dc exec -T frontend wget -q -O /dev/null http://127.0.0.1/api/
dc exec -T frontend-new wget -q -O /dev/null http://127.0.0.1/health
dc exec -T frontend-new wget -q -O /dev/null http://127.0.0.1/api/
dc ps

echo "Deploy OK: $TAG"
