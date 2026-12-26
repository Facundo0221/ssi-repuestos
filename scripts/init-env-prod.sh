#!/usr/bin/env bash
# Crea .env.prod desde scripts/.env.prod.example con los secretos en hex.
# NO imprime los secretos: quedan solo en el archivo (permisos 600).
# Uso: bash scripts/init-env-prod.sh <destino .env.prod> <.env.prod.example> <ALLOWED_ORIGINS> <AGE_RECIPIENT age1...>
set -euo pipefail

DEST="${1:?falta el destino (.env.prod)}"
EXAMPLE="${2:?falta el .env.prod.example}"
ORIGINS="${3:?falta ALLOWED_ORIGINS (ej: http://127.0.0.1:8082 o https://pollo-juan.midominio.com)}"
AGE_PUB="${4:?falta AGE_RECIPIENT (la clave PUBLICA age1...)}"

[ -f "$EXAMPLE" ] || { echo "ABORTO: no existe $EXAMPLE" >&2; exit 1; }
[ -e "$DEST" ] && { echo "ABORTO: $DEST ya existe (no se sobrescribe)" >&2; exit 1; }
[[ "$ORIGINS" =~ ^[A-Za-z0-9:/.,_-]+$ ]] || { echo "ABORTO: ALLOWED_ORIGINS con caracteres no validos" >&2; exit 1; }
[[ "$ORIGINS" != *CAMBIAR* ]] || { echo "ABORTO: ALLOWED_ORIGINS sigue con el placeholder" >&2; exit 1; }
[[ "$AGE_PUB" =~ ^age1[a-z0-9]+$ ]] || { echo "ABORTO: AGE_RECIPIENT no parece una clave publica age1..." >&2; exit 1; }

umask 077
cp "$EXAMPLE" "$DEST"
chmod 600 "$DEST"

poner() {
  local clave="$1" valor="$2"
  if ! grep -q "^${clave}=" "$DEST"; then
    rm -f "$DEST"; echo "ABORTO: ${clave} no esta en el ejemplo" >&2; exit 1
  fi
  sed -i "s|^${clave}=.*|${clave}=${valor}|" "$DEST"
}
descomentar() {
  local clave="$1" valor="$2"
  if ! grep -q "^# ${clave}=" "$DEST"; then
    rm -f "$DEST"; echo "ABORTO: '# ${clave}=' no esta en el ejemplo" >&2; exit 1
  fi
  sed -i "s|^# ${clave}=.*|${clave}=${valor}|" "$DEST"
}

poner POSTGRES_PASSWORD "$(openssl rand -hex 32)"
poner APP_DB_PASSWORD   "$(openssl rand -hex 32)"
poner SECRET_KEY        "$(openssl rand -hex 32)"
poner ROOT_PASSWORD     "$(openssl rand -hex 16)"
poner ALLOWED_ORIGINS   "$ORIGINS"
descomentar AGE_RECIPIENT "$AGE_PUB"
descomentar AGE_IDENTITY  "$HOME/.config/age/ssi-prod.key"

if grep -n "CAMBIAR" "$DEST" > /dev/null; then
  grep -n "CAMBIAR" "$DEST" >&2
  rm -f "$DEST"; echo "ABORTO: quedaron placeholders sin reemplazar" >&2; exit 1
fi

echo "OK: $DEST generado (permisos 600). Los secretos NO se imprimen."
ls -l "$DEST"
echo "Guardá una copia del archivo completo en tu gestor de contraseñas (sin pegarla en el chat)."
