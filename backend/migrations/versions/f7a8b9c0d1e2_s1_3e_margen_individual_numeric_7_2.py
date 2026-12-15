"""S1-3e: margen_individual a numeric(7,2).

S1-3d fijo el tope de margen_pct en 1000 y aplicar-margen lo guarda en
productos.margen_individual, que era numeric(5,2) (max 999.99): margen_pct=1000
desbordaba. Los precios ya son numeric(10,2) desde la baseline, no se tocan.

Revision ID: f7a8b9c0d1e2
Revises: e5f6a7b8c9d0
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa

revision = "f7a8b9c0d1e2"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "productos",
        "margen_individual",
        existing_type=sa.Numeric(5, 2),
        type_=sa.Numeric(7, 2),
        existing_nullable=True,
    )


def downgrade() -> None:
    raise NotImplementedError(
        "S1-3e: volver a numeric(5,2) fallaria con margenes > 999.99. "
        "Restaurar backup si es necesario."
    )
