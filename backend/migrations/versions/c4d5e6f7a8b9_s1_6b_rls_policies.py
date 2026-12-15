"""S1-6b: RLS (aislamiento por tenant) en las 11 tablas con tenant_id.

Cada politica compara tenant_id con app.tenant_id, un setting que la app fija
por transaccion (set_config(..., true)) desde core/tenant.py. Si el setting no
esta, o quedo en '' tras una transaccion anterior de la misma conexion, NULLIF
lo convierte en NULL y la politica no devuelve filas (falla cerrada, sin error:
''::uuid lanzaria una excepcion).

postgres (migrador, superusuario) saltea RLS: migraciones, seed y tests siguen
igual. app_user no es duenio ni superusuario, asi que RLS le aplica; FORCE lo
mantiene aunque algun dia pase a ser duenio.

Decision: SIN RLS en `tenants` (metadata sin datos de negocio; login y
/productos/publico resuelven el tenant por slug antes de tener contexto). Si
algun dia tenants.settings guarda secretos: SECURITY DEFINER + RLS.

REVOKE ALL en platform_users: ningun codigo de la app la usa y guarda hashes.
El downgrade NO lo revierte.

Revision ID: c4d5e6f7a8b9
Revises: b3c4d5e6f7a8
Create Date: 2026-12-15
"""
import sqlalchemy as sa
from alembic import op

revision = "c4d5e6f7a8b9"
down_revision = "b3c4d5e6f7a8"
branch_labels = None
depends_on = None

_TABLAS = [
    "locales", "usuarios", "categorias", "subcategorias", "productos",
    "stock_local", "ajuste_stock", "precio_historial", "ventas", "venta_items",
    "tenant_modules",
]
_EXPR = "tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid"


def upgrade() -> None:
    conn = op.get_bind()

    # Guarda: toda tabla con tenant_id debe estar en _TABLAS (y al reves).
    reales = {r[0] for r in conn.execute(sa.text(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_name = 'tenant_id'"))}
    if reales != set(_TABLAS):
        raise RuntimeError(
            "S1-6b: tablas con tenant_id distintas de _TABLAS. "
            f"Faltan en _TABLAS: {sorted(reales - set(_TABLAS))}; "
            f"sobran: {sorted(set(_TABLAS) - reales)}"
        )

    for t in _TABLAS:
        conn.execute(sa.text(f'ALTER TABLE "{t}" ENABLE ROW LEVEL SECURITY'))
        conn.execute(sa.text(f'ALTER TABLE "{t}" FORCE ROW LEVEL SECURITY'))
        conn.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{t}"'))
        conn.execute(sa.text(
            f'CREATE POLICY tenant_isolation ON "{t}" USING ({_EXPR}) WITH CHECK ({_EXPR})'
        ))

    if conn.execute(sa.text("SELECT to_regclass('public.platform_users')")).scalar():
        conn.execute(sa.text("REVOKE ALL ON TABLE platform_users FROM app_user"))


def downgrade() -> None:
    conn = op.get_bind()
    for t in _TABLAS:
        conn.execute(sa.text(f'DROP POLICY IF EXISTS tenant_isolation ON "{t}"'))
        conn.execute(sa.text(f'ALTER TABLE "{t}" NO FORCE ROW LEVEL SECURITY'))
        conn.execute(sa.text(f'ALTER TABLE "{t}" DISABLE ROW LEVEL SECURITY'))
    # No se revierte el REVOKE de platform_users (mejora de seguridad).
