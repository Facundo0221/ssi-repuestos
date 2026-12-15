"""S1-6a: rol app_user (sin privilegios de superusuario) + grants.

Prepara RLS (S1-6b): la app deja de conectarse como postgres (que saltea RLS)
y usa app_user. Migraciones y seed siguen corriendo como el rol migrador.
No hay cambios de schema ni politicas RLS todavia.

Idempotente: en una DB nueva crea el rol; en una existente reaplica password
y grants. APP_DB_PASSWORD es obligatoria y solo admite A-Z a-z 0-9 _ . ~ -
(minimo 12): asi va sin escapar en el DDL y en la DATABASE_URL.

Revision ID: b3c4d5e6f7a8
Revises: f7a8b9c0d1e2
Create Date: 2026-12-15
"""
import os
import re

import sqlalchemy as sa
from alembic import op

revision = "b3c4d5e6f7a8"
down_revision = "f7a8b9c0d1e2"
branch_labels = None
depends_on = None

_PW_RE = re.compile(r"^[A-Za-z0-9_.~-]{12,}$")
_ATTRS = "NOSUPERUSER NOINHERIT NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"


def _password() -> str:
    pw = os.environ.get("APP_DB_PASSWORD")
    if not pw:
        raise RuntimeError("S1-6a: falta APP_DB_PASSWORD (la usa la migracion para crear app_user)")
    if not _PW_RE.match(pw):
        raise RuntimeError(
            "S1-6a: APP_DB_PASSWORD invalida: solo A-Z a-z 0-9 _ . ~ - y minimo 12 caracteres"
        )
    return pw


def upgrade() -> None:
    pw = _password()  # validada: sin comillas ni ':' -> segura en el DDL y en la URL
    conn = op.get_bind()
    dbname = conn.execute(sa.text("SELECT current_database()")).scalar()
    qdb = '"' + dbname.replace('"', '""') + '"'

    existe = conn.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'")).scalar()
    if existe:
        conn.execute(sa.text(f"ALTER ROLE app_user WITH LOGIN PASSWORD '{pw}' {_ATTRS}"))
    else:
        conn.execute(sa.text(f"CREATE ROLE app_user LOGIN PASSWORD '{pw}' {_ATTRS}"))

    for stmt in (
        f"GRANT CONNECT ON DATABASE {qdb} TO app_user",
        "REVOKE CREATE ON SCHEMA public FROM PUBLIC",
        "GRANT USAGE ON SCHEMA public TO app_user",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user",
        # la app no debe tocar el historial de migraciones
        "REVOKE ALL ON TABLE alembic_version FROM app_user",
        # tablas y secuencias futuras (las crea el migrador, que ejecuta esto)
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user",
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user",
    ):
        conn.execute(sa.text(stmt))


def downgrade() -> None:
    conn = op.get_bind()
    if not conn.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = 'app_user'")).scalar():
        return
    conn.execute(sa.text(
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
        "WHERE usename = 'app_user' AND pid <> pg_backend_pid()"
    ))
    # revoca grants y default privileges en esta DB; sin esto DROP ROLE falla
    conn.execute(sa.text("DROP OWNED BY app_user"))
    conn.execute(sa.text("DROP ROLE app_user"))
