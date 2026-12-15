"""S1-6c: app_user no puede saltearse RLS, y el SQL crudo de la app respeta RLS."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker

from app.core.tenant import as_tenant, bypass_tenant
from app.models import Producto


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    """Sin tenant_modules del legacy (TRUNCATE por test) los endpoints gateados dan 403."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _error_como_app_user(app_engine, sql):
    """Ejecuta `sql` en una conexion real de app_user y devuelve el mensaje del error."""
    with app_engine.connect() as conn:
        with pytest.raises(ProgrammingError) as ei:
            conn.execute(text(sql))
    return str(ei.value).lower()


# ── app_user no puede saltearse RLS ──────────────────────────────────────────

def test_app_user_no_puede_cambiar_a_postgres(app_engine):
    msg = _error_como_app_user(app_engine, "SET ROLE postgres")
    assert "permission denied" in msg


def test_app_user_no_puede_desactivar_rls(app_engine):
    for sql in ("ALTER TABLE productos DISABLE ROW LEVEL SECURITY",
                "ALTER TABLE productos NO FORCE ROW LEVEL SECURITY"):
        msg = _error_como_app_user(app_engine, sql)
        assert "owner" in msg or "permission denied" in msg


def test_app_user_no_puede_borrar_la_politica(app_engine):
    msg = _error_como_app_user(app_engine, "DROP POLICY tenant_isolation ON productos")
    assert "owner" in msg or "permission denied" in msg


def test_app_user_no_puede_leer_platform_users(app_engine):
    msg = _error_como_app_user(app_engine, "SELECT * FROM platform_users")
    assert "permission denied" in msg


def test_app_user_no_es_duenio_de_ninguna_tabla(db):
    duenios = [r[0] for r in db.execute(text(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tableowner = 'app_user'"))]
    assert duenios == []


def test_limitacion_conocida_app_user_puede_elegir_su_tenant(dos_mundos, app_engine):
    """DOCUMENTA UNA LIMITACION (ver ESTADO_ACTUAL.md): app_user puede ejecutar
    set_config('app.tenant_id', ...) con cualquier valor. RLS protege contra un filtro
    olvidado en el codigo de la app, no contra una inyeccion SQL arbitraria. Si algun
    dia se endurece (setting firmado, funcion SECURITY DEFINER), este test se invierte."""
    b = dos_mundos["b"]
    with app_engine.connect() as conn, conn.begin():
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(b)})
        n = conn.execute(text("SELECT COUNT(*) FROM productos WHERE tenant_id = CAST(:t AS uuid)"),
                         {"t": str(b)}).scalar()
        assert n == 1


# ── bypass_tenant (F8): solo lo usa la CLI de provisioning, como postgres ─────

def test_bypass_tenant_no_saltea_rls_con_app_user(dos_mundos, app_engine):
    s = sessionmaker(bind=app_engine, autoflush=False)()
    try:
        as_tenant(s, dos_mundos["a"])
        assert s.query(Producto).count() == 1  # control: con tenant ve lo propio
        s.rollback()
        with bypass_tenant(s):
            assert s.query(Producto).count() == 0  # sin tenant, RLS no devuelve nada
    finally:
        s.close()


# ── SQL crudo de la app corriendo como app_user (RLS activo) ─────────────────

def test_aplicar_margen_como_app_user_no_toca_otro_tenant(db, dos_mundos, gerente_token, client_app_user):
    r = client_app_user.post("/productos/aplicar-margen",
                             json={"margen_pct": 40, "scope": "todos"},
                             headers={"Authorization": f"Bearer {gerente_token}"})
    assert r.status_code == 200, r.text
    assert r.json()["actualizados"] == 1
    precio_a = db.execute(text("SELECT precio FROM productos WHERE id = :p"),
                          {"p": dos_mundos["ids_a"]["producto"]}).scalar()
    precio_b = db.execute(text("SELECT precio FROM productos WHERE id = :p"),
                          {"p": dos_mundos["ids_b"]["producto"]}).scalar()
    assert float(precio_a) == 70.00   # 50 * 1.40
    assert float(precio_b) == 100.00  # intacto


def test_ventas_por_mes_como_app_user_solo_del_tenant(dos_mundos, gerente_token, client_app_user):
    r = client_app_user.get("/ventas/reportes/ventas-por-mes",
                            headers={"Authorization": f"Bearer {gerente_token}"})
    assert r.status_code == 200, r.text
    filas = r.json()
    assert sum(f["cantidad"] for f in filas) == 1
    assert sum(f["monto"] for f in filas) == 100.0
