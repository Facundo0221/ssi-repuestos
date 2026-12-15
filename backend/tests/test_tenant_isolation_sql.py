"""S1-3d: aislamiento de SQL crudo entre tenants (verificado con SQL directo).

Corre como postgres (superusuario): NO prueba RLS, solo el filtro `tenant_id = :tid`
del SQL. El mismo flujo con app_user esta en test_rls_app_user_seguridad.py.
"""
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.core.tenant import as_tenant, LEGACY_TENANT_ID
from app.models import Producto


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    """Sin tenant_modules del legacy (TRUNCATE por test) todo endpoint gateado da 403."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _producto_en(db, tenant_id):
    as_tenant(db, tenant_id)
    p = Producto(nombre="Prod aislamiento", precio=Decimal("100.00"), precio_costo=Decimal("50.00"))
    db.add(p)
    db.commit()
    db.refresh(p)
    p_id = p.id
    as_tenant(db, LEGACY_TENANT_ID)
    return p_id


def _precio(db, producto_id):
    # SQL directo: no pasa por el filtro ORM de tenant, ve las filas de ambos
    db.expire_all()
    return Decimal(db.execute(text("SELECT precio FROM productos WHERE id = :p"),
                              {"p": producto_id}).scalar())


def test_aplicar_margen_no_toca_producto_de_otro_tenant(client, db, gerente_token, tenant_b):
    prod_a = _producto_en(db, LEGACY_TENANT_ID)
    prod_b = _producto_en(db, tenant_b.id)

    r = client.post("/productos/aplicar-margen",
                    json={"margen_pct": 40, "scope": "todos"},
                    headers={"Authorization": f"Bearer {gerente_token}"})
    assert r.status_code == 200, r.text
    assert r.json()["actualizados"] == 1

    assert _precio(db, prod_a) == Decimal("70.00")   # 50 * 1.40
    assert _precio(db, prod_b) == Decimal("100.00")  # intacto
