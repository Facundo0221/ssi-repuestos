"""
test_platform_seed.py — Tests del catálogo de plataforma (S1-1).

Cubre:
- Conteos de modules/templates/template_modules en DB.
- Idempotencia del seed (2 corridas, mismo estado).
- Módulos available vs upcoming.
- Que los template_modules cargados coincidan con catalog.TEMPLATES.
- Validadores de activate/deactivate (deps, obligatorio, available=false).
- CHECKs en DB (slug, status).
"""
import pytest
from sqlalchemy.exc import IntegrityError

from app.core import models_platform
from app.core.catalog import (
    MODULES, TEMPLATES,
    validate_activation, validate_deactivation, CatalogError,
    get_available_modules, get_unavailable_modules,
)
from app.core.seeds import seed_catalog


@pytest.fixture()
def catalog_loaded(db):
    """Carga el catálogo en la DB (después del TRUNCATE de conftest)."""
    seed_catalog()
    return db


# ── Conteos ──────────────────────────────────────────────────────────────

def test_conteos_en_db(catalog_loaded):
    db = catalog_loaded
    n_modules = db.query(models_platform.Module).count()
    n_templates = db.query(models_platform.Template).count()
    n_tm = db.query(models_platform.TemplateModule).count()

    assert n_modules == 20, f"modules: {n_modules}, esperaba 20"
    assert n_templates == 3, f"templates: {n_templates}, esperaba 3"
    assert n_tm == 60, f"template_modules: {n_tm}, esperaba 60"


def test_idempotencia(catalog_loaded):
    db = catalog_loaded
    before = (
        db.query(models_platform.Module).count(),
        db.query(models_platform.Template).count(),
        db.query(models_platform.TemplateModule).count(),
    )
    seed_catalog()  # segunda corrida
    db.expire_all()
    after = (
        db.query(models_platform.Module).count(),
        db.query(models_platform.Template).count(),
        db.query(models_platform.TemplateModule).count(),
    )
    assert before == after, f"Idempotencia rota: antes={before}, después={after}"


def test_modulos_available_vs_upcoming(catalog_loaded):
    db = catalog_loaded
    available = db.query(models_platform.Module).filter(
        models_platform.Module.available == True
    ).all()
    upcoming = db.query(models_platform.Module).filter(
        models_platform.Module.available == False
    ).all()
    assert len(available) == 12, f"available: {len(available)}, esperaba 12"
    assert len(upcoming) == 8, f"upcoming: {len(upcoming)}, esperaba 8"
    assert set(m.name for m in available) == set(get_available_modules())
    assert set(m.name for m in upcoming) == set(get_unavailable_modules())


def test_template_modules_coinciden_con_catalogo(catalog_loaded):
    """El seed debe haber cargado los statuses EXACTOS de catalog.TEMPLATES."""
    db = catalog_loaded
    for tpl_name, tpl_def in TEMPLATES.items():
        tpl = db.query(models_platform.Template).filter(
            models_platform.Template.name == tpl_name
        ).first()
        assert tpl is not None, f"Template {tpl_name} no encontrado en DB"

        tms = db.query(models_platform.TemplateModule).filter(
            models_platform.TemplateModule.template_id == tpl.id
        ).all()
        assert len(tms) == len(tpl_def.module_statuses), (
            f"{tpl_name}: {len(tms)} template_modules, "
            f"esperaba {len(tpl_def.module_statuses)}"
        )

        # Verificar status por módulo
        module_by_id = {
            m.id: m for m in db.query(models_platform.Module).all()
        }
        db_statuses = {
            module_by_id[tm.module_id].name: tm.status for tm in tms
        }
        assert db_statuses == tpl_def.module_statuses, (
            f"{tpl_name}: statuses en DB no coinciden con catalog.py\n"
            f"  DB:     {db_statuses}\n"
            f"  Catálogo: {tpl_def.module_statuses}"
        )


# ── Validadores ──────────────────────────────────────────────────────────

def test_activar_con_deps_faltantes_falla():
    with pytest.raises(CatalogError, match="faltan dependencias"):
        validate_activation("ventas", set())


def test_activar_con_deps_ok():
    # No debe levantar
    validate_activation("ventas", {"catalogo", "usuarios", "locales"})


def test_activar_available_false_falla():
    with pytest.raises(CatalogError, match="no está disponible"):
        validate_activation(
            "clientes",
            {"ventas", "catalogo", "usuarios", "locales"},
        )


def test_desactivar_obligatorio_falla():
    with pytest.raises(CatalogError, match="obligatorio"):
        validate_deactivation("usuarios", {"usuarios", "ventas"}, "Repuestos")


def test_desactivar_con_dependientes_falla():
    with pytest.raises(CatalogError, match="dependen de él"):
        validate_deactivation("ventas", {"ventas", "cierre_caja"}, "Repuestos")


# ── CHECKs en DB ─────────────────────────────────────────────────────────
# Estos tests van directo al SQL, sin pasar por el validador de código.
# Confirman que la DB rechaza datos inválidos incluso si el validador falla.

def test_slug_invalido_rechazado_por_db(catalog_loaded):
    db = catalog_loaded
    tpl = db.query(models_platform.Template).filter(
        models_platform.Template.name == "Repuestos"
    ).first()

    # Slug "AB" tiene 2 caracteres (mínimo 3) → rechazado por CHECK
    with pytest.raises(IntegrityError):
        db.add(models_platform.Tenant(
            slug="AB", nombre="Test", template_id=tpl.id,
        ))
        db.commit()
    db.rollback()


def test_status_invalido_rechazado_por_db(catalog_loaded):
    db = catalog_loaded
    tpl = db.query(models_platform.Template).filter(
        models_platform.Template.name == "Repuestos"
    ).first()

    with pytest.raises(IntegrityError):
        db.add(models_platform.Tenant(
            slug="test-1", nombre="Test", template_id=tpl.id,
            status="invalido",
        ))
        db.commit()
    db.rollback()


def test_tenant_valido_aceptado(catalog_loaded):
    """Un tenant con slug y status válidos se inserta sin problema."""
    db = catalog_loaded
    tpl = db.query(models_platform.Template).filter(
        models_platform.Template.name == "Repuestos"
    ).first()
    tenant = models_platform.Tenant(
        slug="repuestos-centro",
        nombre="Repuestos Centro",
        template_id=tpl.id,
        status="active",
    )
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    assert tenant.id is not None
    assert tenant.slug == "repuestos-centro"
    assert tenant.status == "active"
