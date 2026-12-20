#!/usr/bin/env bash
# Backup de produccion: pg_dump -Fc + tar de static_data (+ cifrado age) + retencion + copia offsite.
# Retencion local: 7 diarios, 4 semanales (domingo), 12 mensuales (dia 1).
# Si algo falla, termina con error y NO rota los backups anteriores.
# Correrlo a mano antes de cualquier operacion sobre el volumen y por cron todos los dias.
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
ALPINE_IMAGE="${ALPINE_IMAGE:-public.ecr.aws/docker/library/alpine:3.20}"
STATIC_VOLUME="${STATIC_VOLUME:-ssi-prod_static_data}"
PG_USER="${POSTGRES_USER:-postgres}"
PG_DB="${POSTGRES_DB:-motorespuesto}"

dc() { docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" "$@"; }

mkdir -p "$BACKUP_DIR"
# Un solo backup a la vez (cron y deploy pueden coincidir): el segundo espera.
exec 9>"$BACKUP_DIR/.backup.lock"
flock 9

WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

TS=$(date -u +%Y%m%d-%H%M%S)
DAY=$(date -u +%d)
DOW=$(date -u +%u)   # 7 = domingo

# 1. Base de datos. Sin la base corriendo NO se genera nada (un backup vacio terminaria rotando los buenos).
if ! dc ps --status running --services | grep -qx db; then
  echo "ERROR: la base no esta corriendo; no se genera backup." >&2
  exit 1
fi
dc exec -T db pg_dump -U "$PG_USER" -Fc "$PG_DB" > "$WORK/db.dump"
test -s "$WORK/db.dump" || { echo "ERROR: pg_dump vacio." >&2; exit 1; }
dc exec -T db pg_restore -l < "$WORK/db.dump" > /dev/null \
  || { echo "ERROR: el dump no se puede leer." >&2; exit 1; }

# 2. Imagenes de productos.
docker volume inspect "$STATIC_VOLUME" > /dev/null 2>&1 \
  || { echo "ERROR: no existe el volumen $STATIC_VOLUME." >&2; exit 1; }
docker run --rm -v "$STATIC_VOLUME:/src:ro" -v "$WORK:/dst" "$ALPINE_IMAGE" \
  tar -czf /dst/static.tar.gz -C /src .

# 3. Manifiesto.
{
  echo "timestamp_utc=$TS"
  echo "db=$PG_DB"
  echo "alembic_version=$(dc exec -T db psql -U "$PG_USER" -d "$PG_DB" -tAc 'SELECT version_num FROM alembic_version' | tr -d '[:space:]')"
} > "$WORK/manifest.txt"

# 4. Archivo unico (+ cifrado).
RAW="$BACKUP_DIR/ssi-prod-${TS}.tar"
tar -cf "$RAW" -C "$WORK" .
OUT="$RAW"
EXT=".tar"
if [ -n "${AGE_RECIPIENT:-}" ] && command -v age > /dev/null 2>&1; then
  age -r "$AGE_RECIPIENT" -o "${RAW}.age" "$RAW"
  rm -f "$RAW"
  OUT="${RAW}.age"
  EXT=".tar.age"
else
  echo "AVISO: sin age o AGE_RECIPIENT: backup local SIN CIFRAR (y no se sube offsite)." >&2
fi

# 5. Copias semanal y mensual.
if [ "$DOW" = "7" ]; then cp "$OUT" "$BACKUP_DIR/ssi-prod-${TS}-weekly${EXT}"; fi
if [ "$DAY" = "01" ]; then cp "$OUT" "$BACKUP_DIR/ssi-prod-${TS}-monthly${EXT}"; fi

# 6. Retencion (solo llega aca si todo lo anterior salio bien).
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'ssi-prod-*.tar*' \
  ! -name '*-weekly.tar*' ! -name '*-monthly.tar*' -mtime +7 -delete
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'ssi-prod-*-weekly.tar*' -mtime +28 -delete
find "$BACKUP_DIR" -maxdepth 1 -type f -name 'ssi-prod-*-monthly.tar*' -mtime +365 -delete

# 7. Offsite: solo si esta cifrado.
if [ -n "${RCLONE_REMOTE:-}" ] && command -v rclone > /dev/null 2>&1; then
  if [ "$EXT" = ".tar.age" ]; then
    rclone copy "$OUT" "$RCLONE_REMOTE" --quiet
  else
    echo "AVISO: no se sube offsite un backup sin cifrar." >&2
  fi
fi

echo "Backup OK: $OUT ($(du -h "$OUT" | cut -f1))"
