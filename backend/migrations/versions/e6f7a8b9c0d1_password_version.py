"""usuarios.password_version + password_changed_at (invalidar tokens al cambiar la clave)

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
"""
from alembic import op

revision = "e6f7a8b9c0d1"
down_revision = "d5e6f7a8b9c0"
branch_labels = None
depends_on = None


def upgrade():
    # IF NOT EXISTS: las columnas ya existen en bases armadas desde models.py.
    # DEFAULT 0 + NOT NULL: los usuarios existentes quedan en versión 0, igual que
    # los tokens ya emitidos (sin claim `pv`), así que el deploy no desloguea a nadie.
    op.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS password_version INTEGER NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMPTZ")


def downgrade():
    op.execute("ALTER TABLE usuarios DROP COLUMN IF EXISTS password_changed_at")
    op.execute("ALTER TABLE usuarios DROP COLUMN IF EXISTS password_version")
