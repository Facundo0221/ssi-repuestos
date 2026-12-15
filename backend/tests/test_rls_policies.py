"""S1-6b: RLS en las tablas con tenant_id (app_user ve solo su tenant).

Los tests de comportamiento usan el rol app_user (SET LOCAL ROLE o un cliente HTTP
con engine app_user): postgres es superusuario y saltea RLS, asi que con el no se
probaria nada.
"""
import os
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker

from app.core.tenant import (
    LEGACY_TENANT_ID, LEGACY_TENANT_SLUG, TENANT_KEY, as_tenant, bypass_tenant,
)
from app.models import Local, Producto, StockLocal
from tests.conftest import GERENTE_PASSWORD

BACKEND_DIR = Path(__file__).resolve().parents[1]

TABLAS_RLS = [
    "locales", "usuarios", "categorias", "subcategorias", "productos",
    "stock_local", "ajuste_stock", "precio_historial", "ventas", "venta_items",
    "tenant_modules",
]


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    """Tras el TRUNCATE por test el legacy queda sin tenant_modules: sin este seed
    los endpoints gateados responden 403 module_disabled."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


@pytest.fixture()
def client_app_user(db, migrated_db):
    """TestClient con UNA sesion nueva por request conectada como app_user: RLS aplica.
    Va ultimo en la firma de los tests: si otro fixture usa `client`, este pisa
    despues el override de get_db."""
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app

    url = make_url(os.environ["DATABASE_URL"]).set(
        username="app_user", password=os.environ["APP_DB_PASSWORD"])
    engine = create_engine(url)
    Sesion = sessionmaker(bind=engine, autoflush=False)

    def _get_db():
        s = Sesion()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()


def _en_tenant(db, tenant_id, objeto):
    """Persiste `objeto` en el tenant dado, devuelve su id y vuelve al legacy."""
    as_tenant(db, tenant_id)
    db.add(objeto)
    db.commit()
    db.refresh(objeto)
    nuevo_id = objeto.id
    as_tenant(db, LEGACY_TENANT_ID)
    return nuevo_id


def _guc(db):
    return db.execute(text("SELECT current_setting('app.tenant_id', true)")).scalar()


def _ids(db, tabla):
    return [r[0] for r in db.execute(text(f"SELECT id FROM {tabla} ORDER BY id"))]


def _como_app_user(db, tenant_id):
    """Dentro de la transaccion actual: rol app_user + setting fijado a mano
    (sin pasar por el ORM). El llamador cierra con db.rollback()."""
    db.execute(text("SET LOCAL ROLE app_user"))
    db.execute(text("SELECT set_config('app.tenant_id', :t, true)"),
               {"t": "" if tenant_id is None else str(tenant_id)})


def _contar_politicas(engine):
    with engine.connect() as conn:
        return conn.execute(text(
            "SELECT COUNT(*) FROM pg_policy WHERE polname = 'tenant_isolation'")).scalar()


# ── Estructura ───────────────────────────────────────────────────────────────

def test_rls_activo_en_todas_las_tablas_con_tenant_id(db):
    con_tenant = [r[0] for r in db.execute(text(
        "SELECT table_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND column_name = 'tenant_id' ORDER BY 1"))]
    assert set(con_tenant) == set(TABLAS_RLS), "cambio el conjunto de tablas con tenant_id"
    for t in con_tenant:
        row = db.execute(text(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = CAST(:t AS regclass)"), {"t": f"public.{t}"}).first()
        assert row.relrowsecurity is True, f"RLS no habilitada en {t}"
        assert row.relforcerowsecurity is True, f"FORCE RLS no habilitado en {t}"
        n = db.execute(text(
            "SELECT COUNT(*) FROM pg_policy WHERE polname = 'tenant_isolation' "
            "AND polrelid = CAST(:t AS regclass)"), {"t": f"public.{t}"}).scalar()
        assert n == 1, f"falta la politica tenant_isolation en {t}"


def test_tenants_queda_sin_rls(db):
    """Decision S1-6b: login y /productos/publico resuelven el tenant por slug sin contexto."""
    assert db.execute(text(
        "SELECT relrowsecurity FROM pg_class WHERE oid = CAST('public.tenants' AS regclass)"
    )).scalar() is False


def test_app_user_no_accede_a_platform_users(db):
    for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        ok = db.execute(text("SELECT has_table_privilege('app_user', 'public.platform_users', :p)"),
                        {"p": priv}).scalar()
        assert ok is False, f"app_user no deberia tener {priv} en platform_users"


# ── Politicas (SQL directo como app_user) ────────────────────────────────────

def test_app_user_ve_solo_el_tenant_del_setting(db, tenant_b):
    local_a = _en_tenant(db, LEGACY_TENANT_ID, Local(nombre="Local A"))
    local_b = _en_tenant(db, tenant_b.id, Local(nombre="Local B"))
    try:
        _como_app_user(db, LEGACY_TENANT_ID)
        ids = _ids(db, "locales")
        assert local_a in ids and local_b not in ids
        db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_b.id)})
        ids = _ids(db, "locales")
        assert local_b in ids and local_a not in ids
    finally:
        db.rollback()


def test_app_user_sin_tenant_no_ve_nada_y_no_falla(db):
    """Tras una transaccion que fijo el setting, la conexion lo conserva como ''
    (no NULL): sin NULLIF, ''::uuid lanzaria un error en vez de devolver 0 filas."""
    _en_tenant(db, LEGACY_TENANT_ID, Local(nombre="Local A"))
    db.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(LEGACY_TENANT_ID)})
    db.commit()
    db.info.pop(TENANT_KEY, None)  # la proxima transaccion arranca sin tenant
    try:
        db.execute(text("SET LOCAL ROLE app_user"))
        assert db.execute(text("SELECT COUNT(*) FROM locales")).scalar() == 0
    finally:
        db.rollback()


def test_app_user_no_modifica_ni_borra_filas_de_otro_tenant(db, tenant_b):
    local_b = _en_tenant(db, tenant_b.id, Local(nombre="Local B"))
    try:
        _como_app_user(db, LEGACY_TENANT_ID)
        r_up = db.execute(text("UPDATE locales SET nombre = 'hack' WHERE id = :i"), {"i": local_b})
        r_del = db.execute(text("DELETE FROM locales WHERE id = :i"), {"i": local_b})
        assert r_up.rowcount == 0
        assert r_del.rowcount == 0
    finally:
        db.rollback()
    nombre = db.execute(text("SELECT nombre FROM locales WHERE id = :i"), {"i": local_b}).scalar()
    assert nombre == "Local B"


def test_app_user_no_inserta_en_otro_tenant(db, tenant_b):
    try:
        _como_app_user(db, LEGACY_TENANT_ID)
        with pytest.raises(ProgrammingError) as ei:
            db.execute(text("INSERT INTO locales (nombre, activo, tenant_id) VALUES ('hack', true, :t)"),
                       {"t": str(tenant_b.id)})
        assert "row-level security" in str(ei.value).lower()
    finally:
        db.rollback()


# ── as_tenant lleva el tenant a Postgres ─────────────────────────────────────

def test_as_tenant_lleva_el_tenant_a_postgres_en_transaccion_activa(db, tenant_b):
    db.execute(text("SELECT 1"))  # transaccion ya iniciada, como en login
    as_tenant(db, tenant_b.id)
    assert _guc(db) == str(tenant_b.id)
    with as_tenant(db, LEGACY_TENANT_ID):
        assert _guc(db) == str(LEGACY_TENANT_ID)
    assert _guc(db) == str(tenant_b.id)


def test_el_setting_se_reaplica_tras_commit(db):
    as_tenant(db, LEGACY_TENANT_ID)
    db.execute(text("SELECT 1"))
    db.commit()
    assert _guc(db) == str(LEGACY_TENANT_ID)  # transaccion nueva, setting repuesto


def test_bypass_deja_el_setting_vacio(db):
    as_tenant(db, LEGACY_TENANT_ID)
    db.execute(text("SELECT 1"))
    with bypass_tenant(db):
        vacio = db.execute(text(
            "SELECT NULLIF(current_setting('app.tenant_id', true), '') IS NULL")).scalar()
        assert vacio is True


# ── La app completa corriendo como app_user (RLS activo) ─────────────────────

def test_login_y_me_como_app_user(db, gerente_user, client_app_user):
    r = client_app_user.post("/auth/login", data={
        "negocio": LEGACY_TENANT_SLUG, "username": "gerente.test", "password": GERENTE_PASSWORD})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    me = client_app_user.get("/auth/me", headers=h)
    assert me.status_code == 200, me.text
    assert me.json()["nombre_real"] == "Gerente Test"


def test_producto_ajeno_404_y_propio_200_como_app_user(db, tenant_b, gerente_token, client_app_user):
    prod_a = _en_tenant(db, LEGACY_TENANT_ID, Producto(
        nombre="Prod A", precio=Decimal("100.00"), precio_costo=Decimal("50.00")))
    prod_b = _en_tenant(db, tenant_b.id, Producto(
        nombre="Prod B", precio=Decimal("100.00"), precio_costo=Decimal("50.00")))
    h = {"Authorization": f"Bearer {gerente_token}"}
    assert client_app_user.get(f"/productos/{prod_a}", headers=h).status_code == 200
    assert client_app_user.get(f"/productos/{prod_b}", headers=h).status_code == 404


def test_publico_como_app_user(db, client_app_user):
    r = client_app_user.get("/productos/publico", params={"negocio": LEGACY_TENANT_SLUG})
    assert r.status_code == 200, r.text
    assert isinstance(r.json(), list)
    assert client_app_user.get("/productos/publico", params={"negocio": "no-existe"}).status_code == 404


def test_escritura_como_app_user_respeta_with_check(db, gerente_token, client_app_user):
    local_a = _en_tenant(db, LEGACY_TENANT_ID, Local(nombre="Local A"))
    r = client_app_user.post(
        "/importar/excel-fila",
        json={"sku": "RLS-001", "nombre": "Fila RLS", "precio_costo": 10.5,
              "cantidad": 3, "local_id": local_a},
        headers={"Authorization": f"Bearer {gerente_token}"})
    assert r.status_code == 200, r.text
    tid = db.execute(text("SELECT tenant_id::text FROM productos WHERE codigo_barras = 'RLS-001'")).scalar()
    assert tid == str(LEGACY_TENANT_ID)


def test_venta_con_varios_commits_como_app_user(db, gerente_token, client_app_user):
    local_a = _en_tenant(db, LEGACY_TENANT_ID, Local(nombre="Local venta"))
    prod = _en_tenant(db, LEGACY_TENANT_ID, Producto(
        nombre="Prod venta", precio=Decimal("100.00"), precio_costo=Decimal("60.00"),
        stock=Decimal("10")))
    as_tenant(db, LEGACY_TENANT_ID)
    db.add(StockLocal(producto_id=prod, local_id=local_a, cantidad=Decimal("10")))
    db.commit()
    r = client_app_user.post(
        f"/ventas/local/{local_a}",
        json={"items": [{"producto_id": prod, "cantidad": 1}]},
        headers={"Authorization": f"Bearer {gerente_token}"})
    assert r.status_code == 201, r.text
    cant = db.execute(text("SELECT cantidad FROM stock_local WHERE producto_id = :p AND local_id = :l"),
                      {"p": prod, "l": local_a}).scalar()
    assert Decimal(cant) == Decimal("9")


# ── Migracion ────────────────────────────────────────────────────────────────

def test_migracion_s1_6b_es_reversible(migrated_db, db_engine):
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    try:
        command.downgrade(cfg, "b3c4d5e6f7a8")
        assert _contar_politicas(db_engine) == 0
    finally:
        command.upgrade(cfg, "head")
    assert _contar_politicas(db_engine) == len(TABLAS_RLS)
