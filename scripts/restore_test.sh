#!/usr/bin/env bash
# Prueba de restauracion (mensual): ultimo backup -> base temporal -> verificaciones -> se borra la temporal.
# Backups cifrados: AGE_IDENTITY apunta a la clave privada de age.
set -euo pipefail
umask 077

REPO_DIR="${REPO_DIR:-/opt/ssi-prod}"
COMPOSE_FILE="$REPO_DIR/docker-compose.prod.yml"
ENV_FILE="$REPO_DIR/.env.prod"
[ -f "$ENV_FILE" ] || { echo "Falta $ENV_FILE" >&2; exit 1; }

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

BACKUP_DIR="${BACKUP_DIR:-/opt/ssi-backups}"
PG_USER="${POSTGRES_USER:-postgres}"

dc() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }

LATEST=$(ls -1t "$BACKUP_DIR"/ssi-prod-*.tar.age "$BACKUP_DIR"/ssi-prod-*.tar 2> /dev/null | head -1 || true)
[ -n "$LATEST" ] || { echo "No hay backups en $BACKUP_DIR" >&2; exit 1; }
echo "Restaurando: $LATEST"

WORK=$(mktemp -d)
RESTORE_DB="restore_test_$(date -u +%Y%m%d%H%M%S)"
limpiar() {
  dc exec -T db dropdb -U "$PG_USER" --if-exists "$RESTORE_DB" > /dev/null 2>&1 || true
  rm -rf "$WORK"
}
trap limpiar EXIT

SRC="$LATEST"
if [[ "$LATEST" == *.age ]]; then
  : "${AGE_IDENTITY:?AGE_IDENTITY es obligatorio para backups cifrados}"
  age -d -i "$AGE_IDENTITY" -o "$WORK/backup.tar" "$LATEST"
  SRC="$WORK/backup.tar"
fi
tar -xf "$SRC" -C "$WORK"
test -s "$WORK/db.dump" || { echo "El backup no contiene db.dump" >&2; exit 1; }
tar -tzf "$WORK/static.tar.gz" > /dev/null || { echo "static.tar.gz ilegible" >&2; exit 1; }

dc exec -T db createdb -U "$PG_USER" "$RESTORE_DB"
dc exec -T db pg_restore -U "$PG_USER" -d "$RESTORE_DB" --no-owner < "$WORK/db.dump"

consulta() { dc exec -T db psql -U "$PG_USER" -d "$RESTORE_DB" -tAc "$1"; }
TENANTS=$(consulta "SELECT count(*) FROM tenants")
POLICIES=$(consulta "SELECT count(*) FROM pg_policies WHERE policyname = 'tenant_isolation'")
HEAD=$(consulta "SELECT version_num FROM alembic_version")
SLUGS=$(consulta "SELECT string_agg(slug, ', ' ORDER BY slug) FROM tenants")

echo "Tenants ($TENANTS): $SLUGS"
echo "Politicas RLS: $POLICIES | esquema: $HEAD"
[ "$TENANTS" -ge 1 ] || { echo "FALLO: no hay tenants" >&2; exit 1; }
[ "$POLICIES" -ge 11 ] || { echo "FALLO: faltan politicas RLS (se esperaban >= 11)" >&2; exit 1; }

echo "Restore test OK."
