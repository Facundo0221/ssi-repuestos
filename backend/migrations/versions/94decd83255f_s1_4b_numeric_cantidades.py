"""S1-4b: cantidades decimales NUMERIC(10,3) + productos.unidad

Cambia 7 columnas Integer -> Numeric(10,3) para soportar venta por kg
(pollería). venta_items.subtotal y ventas.total YA son numeric(10,2),
no se tocan.

Down migration: NotImplementedError. Un downgrade a INTEGER perdería
decimales (1.350 -> 1). Restaurar desde backup si hace falta.

Revision ID: 94decd83255f
Revises: b1d4e2f8c506
Create Date: 2026-12-12
"""
from alembic import op
import sqlalchemy as sa

revision = "94decd83255f"
down_revision = "b1d4e2f8c506"
branch_labels = None
depends_on = None

_COLUMNAS = [
    ("ajuste_stock", "cantidad"),
    ("ajuste_stock", "stock_antes"),
    ("ajuste_stock", "stock_despues"),
    ("productos", "stock"),
    ("productos", "stock_minimo"),
    ("stock_local", "cantidad"),
    ("venta_items", "cantidad"),
]


def upgrade() -> None:
    for tabla, columna in _COLUMNAS:
        op.alter_column(
            tabla,
            columna,
            existing_type=sa.Integer(),
            type_=sa.Numeric(10, 3),
            postgresql_using=f"{columna}::numeric(10,3)",
        )

    op.add_column(
        "productos",
        sa.Column(
            "unidad",
            sa.String(20),
            nullable=False,
            server_default=sa.text("'unidad'"),
        ),
    )


def downgrade() -> None:
    raise NotImplementedError(
        "S1-4b no tiene downgrade: NUMERIC(10,3) -> INTEGER perdería decimales. "
        "Restaurar backup_pre_s1_4b.sql si es necesario."
    )
