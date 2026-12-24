"""ventas.medio_pago (efectivo, transferencia, debito, credito, qr)

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
"""
from alembic import op

revision = "d5e6f7a8b9c0"
down_revision = "c4d5e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade():
    # Nullable: las ventas existentes y las del POS viejo quedan sin medio de pago.
    # IF NOT EXISTS: la columna ya puede existir en bases armadas desde models.py.
    op.execute("ALTER TABLE ventas ADD COLUMN IF NOT EXISTS medio_pago VARCHAR(20)")


def downgrade():
    op.execute("ALTER TABLE ventas DROP COLUMN IF EXISTS medio_pago")
