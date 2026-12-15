"""
test_tenant_id.py — Tests de tenant_id en tablas de negocio (S1-2).

Cubre:
- tenant_id NOT NULL + FK + índice en las 10 tablas de negocio.
- Tenant legacy "motorepuesto" (UUID fijo, plantilla Repuestos).
- Puente S1-2→S1-3: sin tenant_id explícito la fila cae en el tenant legacy
  (ORM y SQL crudo).
- Unicidades por tenant: usuarios.username y productos.codigo_barras.
- Seeds: root dentro del tenant legacy + tenant_modules del legacy.
- Migración: backfill de datos preexistentes y downgrade/upgrade reversible.
"""
import os
import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app import models
from app.core import models_platform
from app.core.seeds import seed_catalog, seed_legacy_tenant
from app.core.tenant import bypass_tenant
from app.models import LEGACY_TENANT_ID, LEGACY_TENANT_SLUG

BACKEND_DIR = Path(__file__).resolve().parent.parent

TABLAS_NEGOCIO = [
    "locales", "usuarios", "categorias", "subcategorias", "productos",
    "stock_local", "ajuste_stock", "precio_historial", "ventas", "venta_items",
]


def _otro_tenant(db, slug: str = "otro-negocio") -> models_platform.Tenant:
    """Crea un segundo tenant (misma plantilla que el legacy)."""
    legacy = db.get(models_platform.Tenant, LEGACY_TENANT_ID)
    t = models_platform.Tenant(slug=slug, nombre="Otro negocio",
                               template_id=legacy.template_id)
    db.add(t)
    db.commit()
    db.refresh(t)
    return t


# ── Esquema ──────────────────────────────────────────────────────────────

def test_tenant_id_not_null_en_las_10_tablas(db):
    rows = db.execute(text("""
        SELECT table_name, is_nullable
        FROM information_schema.columns
        WHERE table_schema = 'public' AND column_name = 'tenant_id'
    """)).all()
    por_tabla = {t: nullable for t, nullable in rows}
    for tabla in TABLAS_NEGOCIO:
        assert tabla in por_tabla, f"{tabla} no tiene columna tenant_id"
        assert por_tabla[tabla] == "NO", f"{tabla}.tenant_id debería ser NOT NULL"


def test_fk_e_indice_de_tenant_id(db):
    insp = inspect(db.get_bind())
    for tabla in TABLAS_NEGOCIO:
        fks = [
            fk for fk in insp.get_foreign_keys(tabla)
            if fk["constrained_columns"] == ["tenant_id"]
        ]
        assert len(fks) == 1, f"{tabla}: falta FK tenant_id → tenants"
        assert fks[0]["referred_table"] == "tenants"
        assert fks[0]["options"].get("ondelete") == "RESTRICT"

        indexados = [
            ix for ix in insp.get_indexes(tabla)
            if ix["column_names"] == ["tenant_id"]
        ]
        assert indexados, f"{tabla}: falta índice sobre tenant_id"


def test_tenant_id_inexistente_rechazado_por_fk(db):
    with bypass_tenant(db):
        with pytest.raises(IntegrityError):
            db.add(models.Local(nombre="Huérfano", tenant_id=uuid.uuid4()))
            db.commit()
        db.rollback()


# ── Tenant legacy y puente ───────────────────────────────────────────────

def test_tenant_legacy_existe(db):
    t = db.get(models_platform.Tenant, LEGACY_TENANT_ID)
    assert t is not None
    assert t.slug == LEGACY_TENANT_SLUG == "motorepuesto"
    assert t.status == "active"
    assert t.template.name == "Repuestos"


def test_orm_sin_tenant_id_falla_por_not_null(db):
    """S1-3b: se quitó el server_default. Un INSERT sin tenant explícito
    falla con IntegrityError (NOT NULL), no cae en el legacy silenciosamente."""
    with bypass_tenant(db):
        with pytest.raises(IntegrityError):
            db.add(models.Local(nombre="Local huérfano"))
            db.commit()
        db.rollback()


def test_sql_crudo_sin_tenant_id_falla_por_not_null(db):
    """S1-3b: se quitó el server_default. Un INSERT crudo sin tenant explícito
    falla con IntegrityError (NOT NULL). El código de producción ya pasa :tid
    explícito (ver test_sql_tenant_scope.py)."""
    with pytest.raises(IntegrityError):
        db.execute(text("INSERT INTO categorias (nombre) VALUES ('Cat cruda')"))
        db.commit()
    db.rollback()


# ── Unicidades por tenant ────────────────────────────────────────────────

def _usuario(tenant_id, username="admin"):
    return models.Usuario(
        tenant_id=tenant_id, username=username,
        password_hash="x", rol="gerente",
    )


def test_username_se_puede_repetir_en_otro_tenant(db):
    otro = _otro_tenant(db)
    with bypass_tenant(db):
        db.add(_usuario(LEGACY_TENANT_ID))
        db.add(_usuario(otro.id))
        db.commit()  # no debe levantar
        n = db.query(models.Usuario).filter(models.Usuario.username == "admin").count()
    assert n == 2


def test_username_repetido_en_mismo_tenant_falla(db):
    db.add(_usuario(LEGACY_TENANT_ID))
    db.commit()
    with pytest.raises(IntegrityError):
        db.add(_usuario(LEGACY_TENANT_ID))
        db.commit()
    db.rollback()


def _producto(tenant_id, codigo):
    return models.Producto(
        tenant_id=tenant_id, nombre="Prod", precio=100, codigo_barras=codigo,
    )


def test_codigo_barras_se_puede_repetir_en_otro_tenant(db):
    otro = _otro_tenant(db)
    with bypass_tenant(db):
        db.add(_producto(LEGACY_TENANT_ID, "7790001"))
        db.add(_producto(otro.id, "7790001"))
        db.commit()  # no debe levantar


def test_codigo_barras_repetido_en_mismo_tenant_falla(db):
    db.add(_producto(LEGACY_TENANT_ID, "7790002"))
    db.commit()
    with pytest.raises(IntegrityError):
        db.add(_producto(LEGACY_TENANT_ID, "7790002"))
        db.commit()
    db.rollback()


def test_codigo_barras_null_se_puede_repetir(db):
    """Productos sin código de barras no chocan entre sí (NULL ≠ NULL)."""
    db.add(_producto(LEGACY_TENANT_ID, None))
    db.add(_producto(LEGACY_TENANT_ID, None))
    db.commit()  # no debe levantar


# ── Seeds ────────────────────────────────────────────────────────────────

def test_seed_root_user_va_al_tenant_legacy(db, monkeypatch):
    monkeypatch.setenv("ROOT_PASSWORD", "una_password_larga_123")
    from app.seed import seed_root_user

    seed_root_user()
    seed_root_user()  # idempotente
    db.expire_all()

    roots = db.query(models.Usuario).filter(models.Usuario.username == "root").all()
    assert len(roots) == 1
    assert roots[0].tenant_id == LEGACY_TENANT_ID
    assert roots[0].rol == "root"


def test_seed_root_no_choca_con_root_de_otro_tenant(db, monkeypatch):
    """Un 'root' en otro tenant no impide crear el root del legacy."""
    otro = _otro_tenant(db)
    with bypass_tenant(db):
        db.add(models.Usuario(tenant_id=otro.id, username="root",
                              password_hash="x", rol="root"))
        db.commit()

    monkeypatch.setenv("ROOT_PASSWORD", "una_password_larga_123")
    from app.seed import seed_root_user
    seed_root_user()

    with bypass_tenant(db):
        assert db.query(models.Usuario).filter(models.Usuario.username == "root").count() == 2


def test_seed_legacy_tenant_modules(db):
    seed_catalog()
    seed_legacy_tenant()
    db.expire_all()

    tms = db.query(models_platform.TenantModule).filter(
        models_platform.TenantModule.tenant_id == LEGACY_TENANT_ID
    ).all()
    por_nombre = {
        m.name: m for m in db.query(models_platform.Module).all()
    }
    estados = {
        next(n for n, m in por_nombre.items() if m.id == tm.module_id): tm.status
        for tm in tms
    }
    assert len(estados) == 20
    assert sum(1 for s in estados.values() if s == "on") == 12
    assert estados["ventas"] == "on"
    assert estados["clientes"] == "off"


def test_seed_legacy_tenant_idempotente_y_no_pisa_cambios(db):
    seed_catalog()
    seed_legacy_tenant()

    tm = db.query(models_platform.TenantModule).join(
        models_platform.Module,
        models_platform.Module.id == models_platform.TenantModule.module_id,
    ).filter(
        models_platform.TenantModule.tenant_id == LEGACY_TENANT_ID,
        models_platform.Module.name == "importacion",
    ).one()
    tm.status = "off"  # decisión del cliente
    db.commit()

    seed_legacy_tenant()  # segunda corrida
    db.expire_all()

    total = db.query(models_platform.TenantModule).filter(
        models_platform.TenantModule.tenant_id == LEGACY_TENANT_ID
    ).count()
    assert total == 20
    assert db.get(models_platform.TenantModule, tm.id).status == "off"


def test_seed_legacy_tenant_sin_catalogo_falla(db):
    with pytest.raises(RuntimeError, match="seed_catalog"):
        seed_legacy_tenant()


# ── Migración: backfill + reversibilidad ─────────────────────────────────

def test_migracion_backfill_y_downgrade_reversible(migrated_db, db_engine):
    """
    Baja a la revisión anterior (sin tenant_id), inserta filas "viejas",
    sube a head y verifica que el backfill las asignó al tenant legacy.
    Además comprueba que el downgrade quita las columnas.
    """
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    prev = "30acd9b75718"

    # 94decd83255f (S1-4b numeric) tiene downgrade=NotImplementedError a
    # propósito. Para poder bajar a `prev`, revertimos su DDL manualmente.
    # También revertimos e5f6a7b8c9d0 (S1-5 plans) manualmente ANTES de
    # stampear, porque si no, al re-upgradear `create_table("plans")` falla.
    with db_engine.begin() as conn:
        # Reverse S1-6b: las politicas RLS dependen de tenant_id; sin sacarlas el
        # downgrade de a7c3f1e92b40 (DROP COLUMN tenant_id) falla.
        for tabla in ["locales", "usuarios", "categorias", "subcategorias", "productos",
                      "stock_local", "ajuste_stock", "precio_historial", "ventas",
                      "venta_items", "tenant_modules"]:
            conn.execute(text(f'DROP POLICY IF EXISTS tenant_isolation ON "{tabla}"'))
            conn.execute(text(f'ALTER TABLE "{tabla}" NO FORCE ROW LEVEL SECURITY'))
            conn.execute(text(f'ALTER TABLE "{tabla}" DISABLE ROW LEVEL SECURITY'))

        # Reverse S1-4b: numeric → integer + drop unidad
        for tabla, columna in [
            ("ajuste_stock", "cantidad"),
            ("ajuste_stock", "stock_antes"),
            ("ajuste_stock", "stock_despues"),
            ("productos", "stock"),
            ("productos", "stock_minimo"),
            ("stock_local", "cantidad"),
            ("venta_items", "cantidad"),
        ]:
            conn.execute(text(
                f"ALTER TABLE {tabla} ALTER COLUMN {columna} "
                f"TYPE integer USING {columna}::integer"
            ))
        conn.execute(text("ALTER TABLE productos DROP COLUMN IF EXISTS unidad"))

        # Reverse S1-5: drop plans table + tenants columns
        conn.execute(text("ALTER TABLE tenants DROP COLUMN IF EXISTS trial_ends_at"))
        conn.execute(text("ALTER TABLE tenants DROP COLUMN IF EXISTS settings"))
        conn.execute(text("ALTER TABLE tenants DROP COLUMN IF EXISTS locale"))
        conn.execute(text("ALTER TABLE tenants DROP COLUMN IF EXISTS currency"))
        conn.execute(text("ALTER TABLE tenants DROP COLUMN IF EXISTS timezone"))
        conn.execute(text("ALTER TABLE tenants DROP COLUMN IF EXISTS plan_id"))
        conn.execute(text("DROP TABLE IF EXISTS plans"))

    # Ahora el schema está consistente con b1d4e2f8c506
    command.stamp(cfg, "b1d4e2f8c506")

    try:
        command.downgrade(cfg, prev)

        insp = inspect(db_engine)
        for tabla in TABLAS_NEGOCIO:
            cols = [c["name"] for c in insp.get_columns(tabla)]
            assert "tenant_id" not in cols, f"{tabla} conserva tenant_id tras downgrade"

        # Filas "viejas" (esquema pre-tenant)
        with db_engine.begin() as conn:
            conn.execute(text("TRUNCATE usuarios, locales, categorias, productos "
                              "RESTART IDENTITY CASCADE"))
            conn.execute(text("INSERT INTO locales (nombre) VALUES ('Local viejo')"))
            conn.execute(text(
                "INSERT INTO usuarios (username, password_hash, rol) "
                "VALUES ('viejo', 'x', 'gerente')"))
            conn.execute(text("INSERT INTO categorias (nombre) VALUES ('Cat vieja')"))
            conn.execute(text(
                "INSERT INTO productos (nombre, precio, codigo_barras) "
                "VALUES ('Prod viejo', 10, 'ABC123')"))

        command.upgrade(cfg, "head")

        with db_engine.connect() as conn:
            for tabla in ("locales", "usuarios", "categorias", "productos"):
                tids = conn.execute(text(f"SELECT DISTINCT tenant_id FROM {tabla}")).scalars().all()
                assert tids == [LEGACY_TENANT_ID], f"{tabla}: backfill incorrecto ({tids})"
            slug = conn.execute(text(
                "SELECT slug FROM tenants WHERE id = :i"), {"i": LEGACY_TENANT_ID}
            ).scalar()
            assert slug == "motorepuesto"
    finally:
        command.upgrade(cfg, "head")  # dejar la DB siempre en head
