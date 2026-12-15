"""
conftest.py — Fixtures de pytest para los tests del backend.

CRÍTICO: los tests SOLO corren contra bases cuyo nombre termine en `_test`.
Esto evita que un test mal escrito borre la base de desarrollo (`motorespuesto`).
"""
import os
from urllib.parse import urlparse

import pytest


# ── Guard de seguridad ─────────────────────────────────────────────────────
# pytest_configure corre ANTES de colectar tests e importar conftest.

def pytest_configure(config):
    url = os.getenv("DATABASE_URL")
    if not url:
        pytest.exit(
            "ABORTADO: DATABASE_URL no configurada. "
            "Definila en el entorno antes de correr los tests.",
            returncode=1,
        )
    db_name = urlparse(url).path.lstrip("/")
    if not db_name.endswith("_test"):
        pytest.exit(
            f"ABORTADO: la base '{db_name}' no termina en '_test'. "
            f"Los tests SOLO pueden correr contra una base de pruebas "
            f"(por ejemplo, 'motorespuesto_test').",
            returncode=1,
        )


# ── Imports de app (después del guard) ────────────────────────────────────
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from alembic import command
from alembic.config import Config


# ── Fixtures de sesión (se ejecutan una vez) ──────────────────────────────

@pytest.fixture(scope="session")
def test_database_url() -> str:
    return os.getenv("DATABASE_URL")


@pytest.fixture(scope="session")
def db_engine(test_database_url: str):
    engine = create_engine(test_database_url)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_db(test_database_url: str, db_engine):
    """Corre alembic upgrade head UNA VEZ por sesión. Idempotente."""
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    return test_database_url


# ── Fixture por test: TRUNCATE para aislamiento ──────────────────────────

@pytest.fixture()
def db(migrated_db: str, db_engine):
    """Sesión SQLAlchemy. TRUNCATE todas las tablas antes del test y recrea el tenant legacy."""
    from app import models  # noqa: F401 — necesario para registrar modelos

    with db_engine.connect() as conn:
        result = conn.execute(text("""
            SELECT tablename FROM pg_tables
            WHERE schemaname = 'public' AND tablename != 'alembic_version'
        """))
        tables = [row[0] for row in result]
        if tables:
            conn.execute(text(
                f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"
            ))
        conn.commit()

    SessionLocal = sessionmaker(bind=db_engine)
    session = SessionLocal()
    try:
        # El TRUNCATE también borró `tenants`/`templates`. Las tablas de negocio
        # tienen tenant_id NOT NULL (S1-2), así que recreamos el tenant legacy
        # (UUID fijo) para que los fixtures y tests puedan insertar filas.
        from app.core.seeds import ensure_legacy_tenant
        from app.core.tenant import as_tenant, LEGACY_TENANT_ID
        ensure_legacy_tenant(session)
        session.commit()
        # S1-3a: la sesión del test arranca "dentro" del tenant legacy. Los
        # fixtures y tests insertan/consultan ahí sin repetir tenant_id; para
        # ver otro tenant usan as_tenant(db, otro) o bypass_tenant(db).
        as_tenant(session, LEGACY_TENANT_ID)
        yield session
    finally:
        session.close()


# ── Cliente de FastAPI ───────────────────────────────────────────────────

@pytest.fixture()
def client(db):
    """TestClient sin auth. get_db override para usar la sesión del test."""
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app

    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture()
def client_real(db, db_engine):
    """
    TestClient con UNA SESIÓN NUEVA POR REQUEST, como en producción.

    El fixture `client` comparte la sesión del test entre requests, y un
    request deja el tenant fijado para el siguiente: eso puede tapar un
    get_current_user que no fije el tenant. Con este cliente cada request
    arranca sin tenant, así que si la autenticación no lo fija, la falla
    cerrada levanta TenantContextError. Usa `db` solo para sembrar datos.
    """
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app

    SessionReal = sessionmaker(bind=db_engine)

    def _get_db():
        s = SessionReal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ── Usuarios de prueba ───────────────────────────────────────────────────

LEGACY_TENANT_SLUG = "motorepuesto"
ROOT_PASSWORD = "test_root_password_12345"
GERENTE_PASSWORD = "test_gerente_password_12345"
VENDEDOR_PASSWORD = "test_vendedor_password_12345"


@pytest.fixture()
def root_user(db):
    from app import models
    from app.auth import hash_password
    u = models.Usuario(
        username="root",
        password_hash=hash_password(ROOT_PASSWORD),
        nombre_real="Root Test",
        rol="root",
        activo=True,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture()
def gerente_user(db):
    from app import models
    from app.auth import hash_password
    u = models.Usuario(
        username="gerente.test",
        password_hash=hash_password(GERENTE_PASSWORD),
        nombre_real="Gerente Test",
        rol="gerente",
        activo=True,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture()
def root_token(client, root_user) -> str:
    r = client.post("/auth/login", data={
        "negocio": LEGACY_TENANT_SLUG,
        "username": "root",
        "password": ROOT_PASSWORD,
    })
    assert r.status_code == 200, f"Login root falló: {r.text}"
    return r.json()["access_token"]


@pytest.fixture()
def gerente_token(client, gerente_user) -> str:
    r = client.post("/auth/login", data={
        "negocio": LEGACY_TENANT_SLUG,
        "username": "gerente.test",
        "password": GERENTE_PASSWORD,
    })
    assert r.status_code == 200, f"Login gerente falló: {r.text}"
    return r.json()["access_token"]


# ── Segundo tenant y fábrica de usuarios (S1-3a) ─────────────────────────

@pytest.fixture()
def tenant_b(db):
    """Un segundo tenant ("negocio-b"), misma plantilla que el legacy.

    S1-5: copia template_modules a tenant_modules (mismo status que el template).
    Sin esto, los endpoints gateados con require_module devuelven 403 y los
    tests de aislamiento pasan falsamente (ambos 403).
    """
    from app.core import models_platform
    from app.core.tenant import LEGACY_TENANT_ID, bypass_tenant

    with bypass_tenant(db):
        legacy = db.get(models_platform.Tenant, LEGACY_TENANT_ID)
        t = models_platform.Tenant(
            slug="negocio-b", nombre="Negocio B", template_id=legacy.template_id,
        )
        db.add(t)
        db.flush()

        # Copiar template_modules → tenant_modules
        tms = db.query(models_platform.TemplateModule).filter(
            models_platform.TemplateModule.template_id == legacy.template_id
        ).all()
        for tm in tms:
            enabled = tm.status in ("obligatorio", "por_defecto")
            db.add(models_platform.TenantModule(
                tenant_id=t.id,
                module_id=tm.module_id,
                status="on" if enabled else "off",
            ))
        db.commit()
        db.refresh(t)
    return t


@pytest.fixture()
def make_usuario(db):
    """
    Fábrica: make_usuario(tenant_id, username, password, rol="gerente", nombre=None).
    Inserta bajo bypass con tenant_id explícito, para poder crear usuarios de
    cualquier tenant sin mover el tenant de la sesión del test.
    """
    from app import models
    from app.auth import hash_password
    from app.core.tenant import bypass_tenant

    def _make(tenant_id, username, password, rol="gerente", nombre=None):
        with bypass_tenant(db):
            u = models.Usuario(
                tenant_id=tenant_id, username=username,
                password_hash=hash_password(password),
                nombre_real=nombre or username, rol=rol, activo=True,
            )
            db.add(u)
            db.commit()
            db.refresh(u)
        return u

    return _make


# ── S1-6c: app_user (RLS aplica) y dos tenants con datos en las 11 tablas ────

@pytest.fixture()
def app_engine(migrated_db):
    """Engine conectado como app_user, el rol sin privilegios con el que corre la app.
    A diferencia de `db_engine` (postgres, superusuario), RLS le aplica."""
    from sqlalchemy.engine import make_url

    url = make_url(os.environ["DATABASE_URL"]).set(
        username="app_user", password=os.environ["APP_DB_PASSWORD"])
    engine = create_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture()
def client_app_user(db, app_engine):
    """TestClient con UNA sesion nueva por request conectada como app_user: RLS aplica.
    Va ultimo en la firma de los tests: si otro fixture usa `client`, este pisa
    despues el override de get_db. (`client_real` usa postgres: NO prueba RLS.)"""
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app

    Sesion = sessionmaker(bind=app_engine, autoflush=False)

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


@pytest.fixture()
def dos_mundos(db, tenant_b):
    """Una fila en cada una de las 11 tablas con tenant_id, para el legacy (A) y
    tenant_b (B). Los tests que lo usan necesitan el seed del catalogo (autouse)
    antes de `tenant_b`: de ahi salen sus tenant_modules.

    Devuelve {"a": uuid, "b": uuid, "ids_a": {...}, "ids_b": {...}}.
    """
    from decimal import Decimal
    from app.core.tenant import LEGACY_TENANT_ID, as_tenant
    from app.models import (
        AjusteStock, Categoria, Local, PrecioHistorial, Producto,
        StockLocal, Subcategoria, Usuario, Venta, VentaItem,
    )

    a, b = LEGACY_TENANT_ID, tenant_b.id

    def _mundo(tenant_id, sufijo):
        as_tenant(db, tenant_id)
        local = Local(nombre=f"Local {sufijo}")
        cat = Categoria(nombre=f"Cat {sufijo}")
        db.add_all([local, cat])
        db.flush()
        sub = Subcategoria(nombre=f"Sub {sufijo}", categoria_id=cat.id)
        db.add(sub)
        db.flush()
        prod = Producto(nombre=f"Prod {sufijo}", precio=Decimal("100.00"),
                        precio_costo=Decimal("50.00"), stock=Decimal("10"),
                        subcategoria_id=sub.id)
        user = Usuario(username=f"user.{sufijo}", password_hash="x",
                       nombre_real=f"User {sufijo}", rol="vendedor", local_id=local.id)
        db.add_all([prod, user])
        db.flush()
        venta = Venta(local_id=local.id, usuario_id=user.id, total=Decimal("100.00"))
        db.add(venta)
        db.flush()
        db.add_all([
            StockLocal(producto_id=prod.id, local_id=local.id, cantidad=Decimal("10")),
            AjusteStock(producto_id=prod.id, local_id=local.id, usuario_id=user.id,
                        cantidad=Decimal("10"), stock_antes=Decimal("0"),
                        stock_despues=Decimal("10"), motivo="seed"),
            PrecioHistorial(producto_id=prod.id, usuario_id=user.id,
                            precio_anterior=Decimal("90.00"), precio_nuevo=Decimal("100.00")),
            VentaItem(venta_id=venta.id, producto_id=prod.id, cantidad=Decimal("1"),
                      precio_unitario=Decimal("100.00"), subtotal=Decimal("100.00")),
        ])
        ids = {"local": local.id, "producto": prod.id, "usuario": user.id, "venta": venta.id}
        db.commit()
        as_tenant(db, LEGACY_TENANT_ID)
        return ids

    return {"a": a, "b": b, "ids_a": _mundo(a, "A"), "ids_b": _mundo(b, "B")}
