"""drop tenant_id default (S1-3b)

Revision ID: b1d4e2f8c506
Revises: a7c3f1e92b40
Create Date: 2026-12-10

S1-3b: se quitó el `server_default` puente de `tenant_id` en las 10 tablas
de negocio. Todos los INSERTs ahora deben pasar `tenant_id` explícito
(ORM lo hace vía before_flush, SQL crudo vía require_tenant_id).

Si un INSERT no pasa tenant_id, falla con NOT NULL (ruidoso, no silencioso).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b1d4e2f8c506'
down_revision: Union[str, None] = 'a7c3f1e92b40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


LEGACY_TENANT_ID = "00000000-0000-4000-8000-000000000001"

TABLES = [
    "locales", "usuarios", "categorias", "subcategorias", "productos",
    "stock_local", "ajuste_stock", "precio_historial", "ventas", "venta_items",
]


def upgrade() -> None:
    for table in TABLES:
        op.alter_column(table, 'tenant_id', server_default=None)


def downgrade() -> None:
    for table in TABLES:
        op.alter_column(
            table, 'tenant_id',
            existing_type=sa.dialects.postgresql.UUID(as_uuid=True),
            server_default=sa.text(f"'{LEGACY_TENANT_ID}'"),
        )
