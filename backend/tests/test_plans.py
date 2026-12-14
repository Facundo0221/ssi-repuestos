"""
Tests de S1 Parte 2: tabla plans + seed_plans + defaults de Tenant.
"""
from decimal import Decimal

import pytest

from app.core import models_platform
from app.core.seeds import seed_plans


@pytest.fixture()
def plans_cargados(db):
    """Carga los 3 planes en la DB de test."""
    seed_plans()
    return db


def test_seed_plans_carga_los_3(plans_cargados):
    """seed_plans() inserta 3 planes: business, free, pro."""
    db = plans_cargados
    plans = db.query(models_platform.Plan).order_by(models_platform.Plan.code).all()
    assert len(plans) == 3
    codes = [p.code for p in plans]
    assert codes == ["business", "free", "pro"]


def test_seed_plans_idempotente(plans_cargados):
    """Correr seed_plans() dos veces no duplica."""
    db = plans_cargados
    seed_plans()
    assert db.query(models_platform.Plan).count() == 3


def test_plan_free_limites(plans_cargados):
    """Free: 1 local, 2 usuarios, 50 productos, price 0."""
    db = plans_cargados
    free = db.query(models_platform.Plan).filter_by(code="free").one()
    assert free.price == Decimal("0")
    assert free.limits == {"locales": 1, "usuarios": 2, "productos": 50}
    assert "ventas" in free.included_modules
    assert "inventario" not in free.included_modules


def test_plan_pro_limites(plans_cargados):
    """Pro: 5 locales, 10 usuarios, 1000 productos, price 5000."""
    db = plans_cargados
    pro = db.query(models_platform.Plan).filter_by(code="pro").one()
    assert pro.price == Decimal("5000")
    assert pro.limits == {"locales": 5, "usuarios": 10, "productos": 1000}
    assert "inventario" in pro.included_modules


def test_plan_business_sin_limites(plans_cargados):
    """Business: sin límites, todos los módulos (None = sin restricción)."""
    db = plans_cargados
    biz = db.query(models_platform.Plan).filter_by(code="business").one()
    assert biz.limits is None
    assert biz.included_modules is None


def test_tenant_legacy_defaults(db):
    """El tenant legacy tiene defaults de timezone/currency/locale y plan_id NULL."""
    from app.core.tenant import LEGACY_TENANT_ID
    legacy = db.get(models_platform.Tenant, LEGACY_TENANT_ID)
    assert legacy is not None
    assert legacy.timezone == "America/Argentina/Buenos_Aires"
    assert legacy.currency == "ARS"
    assert legacy.locale == "es-AR"
    assert legacy.plan_id is None  # legacy = grandfathered, sin plan asignado
