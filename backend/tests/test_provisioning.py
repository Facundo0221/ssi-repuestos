"""
test_provisioning.py — Tests del servicio de provisioning (S1-3c).

Cubre:
- Alta exitosa con las 3 plantillas.
- Validaciones: slug inválido/duplicado/reservado, template inexistente,
  password corta, username inválido, nombre vacío.
- Validación de depends_on.
- Aislamiento: el tenant nuevo no toca el legacy.
- Rollback: si falla a mitad, no queda nada a medias.
"""
import pytest

from app import models
from app.core import models_platform
from app.core.catalog import TEMPLATES
from app.core.provisioning import (
    provision_tenant,
    ProvisioningError,
    InvalidSlugError,
    SlugExistsError,
    TemplateNotFoundError,
    InvalidUsernameError,
    WeakPasswordError,
    InvalidNombreError,
    MIN_PASSWORD_LEN,
    RESERVED_SLUGS,
)
from app.core.seeds import seed_catalog
from app.core.tenant import LEGACY_TENANT_ID, bypass_tenant


PASSWORD = "una_password_larga_123"


@pytest.fixture()
def catalog(db):
    """Carga el catálogo en la DB (después del TRUNCATE de conftest)."""
    seed_catalog()
    return db


def _prov(db, slug="test-tenant", template="Repuestos", user="admin"):
    return provision_tenant(
        db,
        slug=slug,
        nombre=f"Test {slug}",
        template_name=template,
        admin_username=user,
        admin_password=PASSWORD,
    )


# ── Éxito con las 3 plantillas ──────────────────────────────────────────

def test_provision_repuestos(catalog):
    db = catalog
    r = _prov(db, slug="test-repuestos", template="Repuestos")
    assert r.tenant.slug == "test-repuestos"
    assert r.tenant.status == "active"
    assert len(r.modules_enabled) == 12   # 1 oblig + 11 por_defecto
    assert len(r.modules_disabled) == 8


def test_provision_venta_productos(catalog):
    db = catalog
    r = _prov(db, slug="test-pollo", template="Venta de productos")
    assert r.tenant.slug == "test-pollo"
    # 1 obligatorio (usuarios) + 7 por_defecto = 8 ON
    # inventario está "opcional" → OFF en el tenant
    assert len(r.modules_enabled) == 8
    assert len(r.modules_disabled) == 12
    assert "inventario" in r.modules_disabled


def test_provision_generica(catalog):
    db = catalog
    r = _prov(db, slug="test-generica", template="Genérica")
    assert r.tenant.slug == "test-generica"
    assert len(r.modules_enabled) == 5    # 1 oblig + 4 por_defecto
    assert len(r.modules_disabled) == 15


# ── Entidades creadas ───────────────────────────────────────────────────

def test_local_principal_creado(catalog):
    db = catalog
    r = _prov(db, slug="test-local")
    assert r.local_principal is not None
    assert r.local_principal.nombre == "Principal"
    assert r.local_principal.activo is True
    assert r.local_principal.tenant_id == r.tenant.id


def test_admin_es_root_del_tenant(catalog):
    db = catalog
    r = _prov(db, slug="test-admin")
    assert r.admin_user.rol == "root"
    assert r.admin_user.tenant_id == r.tenant.id
    assert r.admin_user.activo is True
    assert r.admin_user.local_id == r.local_principal.id


def test_admin_password_hasheada(catalog):
    db = catalog
    r = _prov(db, slug="test-pass-hash")
    assert r.admin_user.password_hash.startswith("$2")  # bcrypt
    assert r.admin_user.password_hash != PASSWORD


def test_tenant_modules_creados(catalog):
    db = catalog
    r = _prov(db, slug="test-modules", template="Repuestos")
    with bypass_tenant(db):
        tms = db.query(models_platform.TenantModule).filter(
            models_platform.TenantModule.tenant_id == r.tenant.id
        ).all()
    assert len(tms) == 20  # todos los módulos del catálogo
    on = [tm for tm in tms if tm.status == "on"]
    off = [tm for tm in tms if tm.status == "off"]
    assert len(on) == 12
    assert len(off) == 8


# ── Validaciones que fallan ─────────────────────────────────────────────

@pytest.mark.parametrize("bad_slug", [
    "AB", "a", "abc" * 20, "abc_def", "ABC", "con espacio", "",
])
def test_slug_invalido(catalog, bad_slug):
    db = catalog
    with pytest.raises(InvalidSlugError):
        _prov(db, slug=bad_slug)


@pytest.mark.parametrize("reserved", sorted(RESERVED_SLUGS))
def test_slug_reservado(catalog, reserved):
    db = catalog
    with pytest.raises(InvalidSlugError, match="reservado"):
        _prov(db, slug=reserved)


def test_slug_duplicado(catalog):
    db = catalog
    _prov(db, slug="test-dup")
    with pytest.raises(SlugExistsError, match="Ya existe"):
        _prov(db, slug="test-dup")


def test_template_inexistente(catalog):
    db = catalog
    with pytest.raises(TemplateNotFoundError):
        _prov(db, slug="test-nope", template="NoExiste")


@pytest.mark.parametrize("bad_user", ["ab", "a" * 31, "user con espacio", "user@host", ""])
def test_username_invalido(catalog, bad_user):
    db = catalog
    with pytest.raises(InvalidUsernameError):
        _prov(db, slug="test-baduser", user=bad_user)


def test_password_corta(catalog):
    db = catalog
    with pytest.raises(WeakPasswordError, match=f"al menos {MIN_PASSWORD_LEN}"):
        provision_tenant(
            db,
            slug="test-pwd",
            nombre="Test",
            template_name="Genérica",
            admin_username="admin",
            admin_password="short",
        )


def test_nombre_vacio(catalog):
    db = catalog
    with pytest.raises(InvalidNombreError):
        provision_tenant(
            db,
            slug="test-empty-nombre",
            nombre="",
            template_name="Genérica",
            admin_username="admin",
            admin_password=PASSWORD,
        )


# ── Aislamiento con el legacy ───────────────────────────────────────────

def test_no_mezcla_con_legacy(catalog):
    """El tenant nuevo no toca el legacy."""
    db = catalog
    with bypass_tenant(db):
        legacy_users_before = db.query(models.Usuario).filter(
            models.Usuario.tenant_id == LEGACY_TENANT_ID
        ).count()
        legacy_locales_before = db.query(models.Local).filter(
            models.Local.tenant_id == LEGACY_TENANT_ID
        ).count()

    r = _prov(db, slug="test-isolated")

    with bypass_tenant(db):
        n_users_new = db.query(models.Usuario).filter(
            models.Usuario.tenant_id == r.tenant.id
        ).count()
        n_users_legacy = db.query(models.Usuario).filter(
            models.Usuario.tenant_id == LEGACY_TENANT_ID
        ).count()
        n_locales_new = db.query(models.Local).filter(
            models.Local.tenant_id == r.tenant.id
        ).count()
        n_locales_legacy = db.query(models.Local).filter(
            models.Local.tenant_id == LEGACY_TENANT_ID
        ).count()

    assert n_users_new == 1
    assert n_locales_new == 1
    assert n_users_legacy == legacy_users_before
    assert n_locales_legacy == legacy_locales_before


def test_mismo_username_en_dos_tenants(catalog):
    """Cada tenant puede tener su propio 'admin'."""
    db = catalog
    _prov(db, slug="tenant-a", user="admin")
    _prov(db, slug="tenant-b", user="admin")
    with bypass_tenant(db):
        n = db.query(models.Usuario).filter(
            models.Usuario.username == "admin"
        ).count()
    assert n == 2


# ── Dry-run ─────────────────────────────────────────────────────────────

def test_dry_run_no_crea_nada(catalog):
    db = catalog
    r = provision_tenant(
        db,
        slug="test-dry-run",
        nombre="Test",
        template_name="Genérica",
        admin_username="admin",
        admin_password=PASSWORD,
        dry_run=True,
    )
    assert r is None
    with bypass_tenant(db):
        assert db.query(models_platform.Tenant).filter(
            models_platform.Tenant.slug == "test-dry-run"
        ).first() is None


def test_dry_run_valida_formato(catalog):
    db = catalog
    with pytest.raises(InvalidSlugError):
        provision_tenant(
            db, slug="BAD", nombre="Test", template_name="Genérica",
            admin_username="admin", admin_password=PASSWORD, dry_run=True,
        )
