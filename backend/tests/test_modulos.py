"""
test_modulos.py — Tests de is_module_enabled (S1-4).

Cubre:
- Módulo ON → True
- Módulo OFF → False
- Módulo no configurado → False (fail-closed)
- Sin tenant en sesión → TenantContextError
- Módulo obligatorio (usuarios) siempre ON en el legacy
"""
import pytest

from app.core import models_platform
from app.core.modules import is_module_enabled
from app.core.provisioning import provision_tenant
from app.core.seeds import seed_catalog, seed_legacy_tenant
from app.core.tenant import (
    LEGACY_TENANT_ID, as_tenant, bypass_tenant,
)


@pytest.fixture()
def catalog(db):
    """Carga el catálogo (modules, templates, template_modules)."""
    seed_catalog()
    return db


@pytest.fixture()
def tenant_con_inventario(catalog):
    """El legacy tiene plantilla Repuestos (inventario ON)."""
    db = catalog
    seed_legacy_tenant()
    return db.get(models_platform.Tenant, LEGACY_TENANT_ID)


@pytest.fixture()
def tenant_sin_inventario(catalog):
    """Tenant nuevo con plantilla Venta de productos (inventario OFF)."""
    db = catalog
    r = provision_tenant(
        db,
        slug="polleria-test",
        nombre="Pollería Test",
        template_name="Venta de productos",
        admin_username="admin",
        admin_password="password-test-123",
    )
    yield r
    # Cleanup: borrar hijos → padre (las FKs son RESTRICT, hay que respetar el orden)
    from app import models
    with bypass_tenant(db):
        db.query(models.Usuario).filter(
            models.Usuario.tenant_id == r.tenant_id
        ).delete()
        db.query(models.Local).filter(
            models.Local.tenant_id == r.tenant_id
        ).delete()
        db.query(models_platform.TenantModule).filter(
            models_platform.TenantModule.tenant_id == r.tenant_id
        ).delete()
        db.query(models_platform.Tenant).filter(
            models_platform.Tenant.id == r.tenant_id
        ).delete()
        db.commit()


# ── Tests de is_module_enabled ──────────────────────────────────────────

def test_modulo_inventario_on(tenant_con_inventario, catalog):
    """Tenant legacy (Repuestos) tiene inventario ON."""
    db = catalog
    with as_tenant(db, LEGACY_TENANT_ID):
        assert is_module_enabled(db, "inventario") is True


def test_modulo_inventario_off(tenant_sin_inventario, catalog):
    """Tenant pollería (Venta de productos) tiene inventario OFF."""
    db = catalog
    with as_tenant(db, tenant_sin_inventario.tenant_id):
        assert is_module_enabled(db, "inventario") is False


def test_modulo_obligatorio_siempre_on(tenant_sin_inventario, catalog):
    """Usuarios es obligatorio en todas las plantillas."""
    db = catalog
    with as_tenant(db, tenant_sin_inventario.tenant_id):
        assert is_module_enabled(db, "usuarios") is True


def test_modulo_ventas_on_en_polleria(tenant_sin_inventario, catalog):
    """Ventas está ON en la pollería (es el core del negocio)."""
    db = catalog
    with as_tenant(db, tenant_sin_inventario.tenant_id):
        assert is_module_enabled(db, "ventas") is True


def test_modulo_inexistente_es_false(tenant_sin_inventario, catalog):
    """Un módulo que no existe en el catálogo → False (fail-closed)."""
    db = catalog
    with as_tenant(db, tenant_sin_inventario.tenant_id):
        assert is_module_enabled(db, "modulo_que_no_existe") is False


def test_modulo_no_configurado_es_false(catalog):
    """Si el tenant no tiene el módulo en tenant_modules → False."""
    db = catalog
    # Crear un tenant manualmente SIN tenant_modules
    with bypass_tenant(db):
        from app.core.catalog import TEMPLATES
        tpl = db.query(models_platform.Template).filter(
            models_platform.Template.name == "Genérica"
        ).first()
        t = models_platform.Tenant(
            slug="tenant-huerfano",
            nombre="Tenant sin módulos",
            template_id=tpl.id,
            status="active",
        )
        db.add(t)
        db.commit()
        db.refresh(t)
        tid = t.id

    try:
        with as_tenant(db, tid):
            # "importacion" no está en Genérica (off)
            assert is_module_enabled(db, "importacion") is False
    finally:
        with bypass_tenant(db):
            db.query(models_platform.TenantModule).filter(
                models_platform.TenantModule.tenant_id == tid
            ).delete()
            db.query(models_platform.Tenant).filter(
                models_platform.Tenant.id == tid
            ).delete()
            db.commit()


def test_sin_tenant_lanza_error(catalog):
    """Sin tenant en la sesión, is_module_enabled falla cerrado."""
    from app.core.tenant import TenantContextError
    db = catalog
    with bypass_tenant(db):
        with pytest.raises(TenantContextError):
            is_module_enabled(db, "inventario")
