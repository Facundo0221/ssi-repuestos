"""S1-6c: aislamiento por tenant en las 11 tablas, con datos reales de dos tenants.

Todo test que verifica aislamiento corre como app_user (SET LOCAL ROLE o una
conexion real): postgres es superusuario y saltea RLS. Los controles que leen
como postgres estan marcados y solo confirman que el fixture creo los datos.
"""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError

TABLAS_RLS = [
    "locales", "usuarios", "categorias", "subcategorias", "productos",
    "stock_local", "ajuste_stock", "precio_historial", "ventas", "venta_items",
    "tenant_modules",
]


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    """Sin tenant_modules del legacy (TRUNCATE por test) tenant_b tampoco los copia."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _contar(db, tabla, tenant_id):
    return db.execute(
        text(f"SELECT COUNT(*) FROM {tabla} WHERE tenant_id = CAST(:t AS uuid)"),
        {"t": str(tenant_id)},
    ).scalar()


def _como_app_user(db, tenant_id):
    """Dentro de la transaccion actual: rol app_user + setting fijado a mano
    (sin pasar por el ORM). El llamador cierra con db.rollback()."""
    db.execute(text("SET LOCAL ROLE app_user"))
    db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})


@pytest.mark.parametrize("tabla", TABLAS_RLS)
def test_aislamiento_por_tabla(db, dos_mundos, tabla):
    a, b = dos_mundos["a"], dos_mundos["b"]

    # Control (como postgres: NO prueba RLS): ambos tenants tienen filas en la tabla.
    for t in (a, b):
        assert _contar(db, tabla, t) >= 1, f"el fixture no creo filas del tenant {t} en {tabla}"

    try:
        _como_app_user(db, a)

        # SELECT: ve lo propio (control para que no pase vacio) y nada ajeno.
        assert _contar(db, tabla, a) >= 1, f"app_user no ve sus propias filas en {tabla}"
        assert _contar(db, tabla, b) == 0, f"FUGA: app_user ve filas de otro tenant en {tabla}"
        assert db.execute(text(f"SELECT COUNT(*) FROM {tabla} WHERE tenant_id <> CAST(:t AS uuid)"),
                          {"t": str(a)}).scalar() == 0

        # UPDATE / DELETE de filas ajenas: USING las oculta, afectan 0 filas (sin error).
        up = db.execute(text(f"UPDATE {tabla} SET tenant_id = tenant_id WHERE tenant_id = CAST(:t AS uuid)"),
                        {"t": str(b)})
        assert up.rowcount == 0, f"app_user pudo UPDATE filas ajenas en {tabla}"
        de = db.execute(text(f"DELETE FROM {tabla} WHERE tenant_id = CAST(:t AS uuid)"), {"t": str(b)})
        assert de.rowcount == 0, f"app_user pudo DELETE filas ajenas en {tabla}"

        # WITH CHECK: mover una fila propia a otro tenant esta prohibido (error, no 0 filas).
        with pytest.raises(ProgrammingError) as ei:
            db.execute(text(f"UPDATE {tabla} SET tenant_id = CAST(:b AS uuid) WHERE tenant_id = CAST(:a AS uuid)"),
                       {"a": str(a), "b": str(b)})
        assert "row-level security" in str(ei.value).lower(), str(ei.value)
    finally:
        db.rollback()

    # Control (como postgres): nada de lo anterior cambio los datos del otro tenant.
    assert _contar(db, tabla, b) >= 1


def test_misma_conexion_alternando_tenants_no_filtra(dos_mundos, app_engine):
    """Conexion real de app_user (sin SET ROLE), reutilizada como en el pool de produccion:
    A, B, A, B y una transaccion sin tenant (el setting queda residual en '')."""
    a, b = dos_mundos["a"], dos_mundos["b"]
    with app_engine.connect() as conn:
        for _ in range(2):
            for propio, ajeno in ((a, b), (b, a)):
                with conn.begin():
                    conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(propio)})
                    n_propio = conn.execute(
                        text("SELECT COUNT(*) FROM productos WHERE tenant_id = CAST(:t AS uuid)"),
                        {"t": str(propio)}).scalar()
                    n_ajeno = conn.execute(
                        text("SELECT COUNT(*) FROM productos WHERE tenant_id = CAST(:t AS uuid)"),
                        {"t": str(ajeno)}).scalar()
                    assert n_propio == 1, "app_user no ve su producto"
                    assert n_ajeno == 0, "FUGA entre tenants en la misma conexion"
        with conn.begin():  # sin set_config: el setting vale '' y debe dar 0 filas, no un error
            assert conn.execute(text("SELECT COUNT(*) FROM productos")).scalar() == 0
