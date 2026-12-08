"""tenant_id en tablas de negocio (S1-2)

Revision ID: a7c3f1e92b40
Revises: 30acd9b75718
Create Date: 2026-12-08 10:30:00.000000

Convierte la base mono-negocio en multi-tenant (columna + datos; el
aislamiento en las consultas llega en S1-3).

Fase 0  Crea el tenant legacy "motorepuesto" (UUID fijo) y, si falta, la
        plantilla "Repuestos". El catálogo completo (módulos, template_modules
        y tenant_modules del legacy) lo carga el seed, no la migración.
Fase 1  ADD COLUMN tenant_id (nullable) en las 10 tablas de negocio.
Fase 2  Backfill: todas las filas existentes pasan al tenant legacy.
Fase 3  NOT NULL + server_default (puente hasta S1-3) + FK + índice.
Después: unicidades globales → por tenant
        usuarios.username          → UNIQUE (tenant_id, username)
        productos.codigo_barras    → UNIQUE (tenant_id, codigo_barras)

Downgrade revierte todo. Ojo: volver a `UNIQUE(codigo_barras)` global falla
si ya hay dos tenants con el mismo código de barras (comportamiento esperado).
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'a7c3f1e92b40'
down_revision: Union[str, None] = '30acd9b75718'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Las migraciones son inmutables: los valores van literales, sin importar de
# app.models (si mañana cambia la constante, esta migración no debe cambiar).
LEGACY_TENANT_ID = "00000000-0000-4000-8000-000000000001"
LEGACY_TENANT_SLUG = "motorepuesto"

# Orden de creación (padres primero). Para el downgrade se recorre al revés.
TABLES = [
    "locales",
    "usuarios",
    "categorias",
    "subcategorias",
    "productos",
    "stock_local",
    "ajuste_stock",
    "precio_historial",
    "ventas",
    "venta_items",
]


def upgrade() -> None:
    # ── Fase 0: tenant legacy ───────────────────────────────────────────────
    op.execute(sa.text("""
        INSERT INTO templates (name, description)
        VALUES ('Repuestos', 'Tienda de repuestos de motos')
        ON CONFLICT (name) DO NOTHING
    """))
    op.execute(sa.text(f"""
        INSERT INTO tenants (id, slug, nombre, template_id, status)
        SELECT '{LEGACY_TENANT_ID}', '{LEGACY_TENANT_SLUG}', 'MotoRepuesto SSI',
               t.id, 'active'
        FROM templates t
        WHERE t.name = 'Repuestos'
        ON CONFLICT (id) DO NOTHING
    """))

    # ── Fase 1: columna nullable ────────────────────────────────────────────
    for table in TABLES:
        op.add_column(
            table,
            sa.Column('tenant_id', postgresql.UUID(as_uuid=True), nullable=True),
        )

    # ── Fase 2: backfill ────────────────────────────────────────────────────
    for table in TABLES:
        op.execute(sa.text(
            f"UPDATE {table} SET tenant_id = '{LEGACY_TENANT_ID}' "
            f"WHERE tenant_id IS NULL"
        ))

    # ── Fase 3: NOT NULL + default puente + FK + índice ─────────────────────
    for table in TABLES:
        op.alter_column(
            table, 'tenant_id',
            existing_type=postgresql.UUID(as_uuid=True),
            nullable=False,
            server_default=sa.text(f"'{LEGACY_TENANT_ID}'"),
        )
        op.create_foreign_key(
            f'fk_{table}_tenant_id_tenants',
            table, 'tenants',
            ['tenant_id'], ['id'],
            ondelete='RESTRICT',
        )
        op.create_index(f'ix_{table}_tenant_id', table, ['tenant_id'], unique=False)

    # ── Unicidades: de globales a por tenant ────────────────────────────────
    # usuarios.username: el índice único ix_usuarios_username pasa a no-único.
    op.drop_index('ix_usuarios_username', table_name='usuarios')
    op.create_index('ix_usuarios_username', 'usuarios', ['username'], unique=False)
    op.create_unique_constraint(
        'uq_usuarios_tenant_username', 'usuarios', ['tenant_id', 'username']
    )

    # productos.codigo_barras: UNIQUE global (nombre por defecto de Postgres).
    op.drop_constraint('productos_codigo_barras_key', 'productos', type_='unique')
    op.create_unique_constraint(
        'uq_productos_tenant_codigo_barras', 'productos',
        ['tenant_id', 'codigo_barras'],
    )


def downgrade() -> None:
    # Unicidades por tenant → globales
    op.drop_constraint('uq_productos_tenant_codigo_barras', 'productos', type_='unique')
    op.create_unique_constraint('productos_codigo_barras_key', 'productos', ['codigo_barras'])

    op.drop_constraint('uq_usuarios_tenant_username', 'usuarios', type_='unique')
    op.drop_index('ix_usuarios_username', table_name='usuarios')
    op.create_index('ix_usuarios_username', 'usuarios', ['username'], unique=True)

    # Quitar índice, FK y columna (hijos primero)
    for table in reversed(TABLES):
        op.drop_index(f'ix_{table}_tenant_id', table_name=table)
        op.drop_constraint(f'fk_{table}_tenant_id_tenants', table, type_='foreignkey')
        op.drop_column(table, 'tenant_id')

    # El tenant legacy y la plantilla "Repuestos" NO se borran: son datos de
    # plataforma, y sus tablas las elimina el downgrade de la migración anterior.
