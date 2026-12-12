"""
test_ventas.py — Smoke tests de ventas (S0-2 / S0-4.5).

Verifica:
- Crear una venta descuenta stock (local y global).
- Anular una venta repone stock (local y global).
- Vender más cantidad que el stock disponible → 400.

No testea reportes ni cierre de caja (fuera del alcance de S0-4.5).
"""
from decimal import Decimal
import pytest

from app import models


@pytest.fixture(autouse=True)
def _seed_catalog_para_ventas(db):
    """
    S1-4: los tests de ventas necesitan que el tenant legacy tenga
    tenant_modules cargado (con `inventario` ON) para que
    is_module_enabled() devuelva True y se descuente stock.
    """
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


@pytest.fixture()
def local_con_stock(db):
    """Crea un local, un producto con stock 10 en ese local, y devuelve (local, producto, stock_local)."""
    local = models.Local(nombre="Local Test S0-4", activo=True)
    db.add(local)
    db.commit()
    db.refresh(local)

    cat = models.Categoria(nombre="Cat Test S0-4")
    db.add(cat)
    db.commit()
    db.refresh(cat)

    sub = models.Subcategoria(nombre="Sub Test S0-4", categoria_id=cat.id)
    db.add(sub)
    db.commit()
    db.refresh(sub)

    prod = models.Producto(
        nombre="Producto Test Ventas",
        precio=1000,
        precio_costo=600,
        subcategoria_id=sub.id,
        activo=True,
        stock=10,
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)

    sl = models.StockLocal(
        producto_id=prod.id,
        local_id=local.id,
        cantidad=10,
    )
    db.add(sl)
    db.commit()
    db.refresh(sl)

    return local, prod, sl


def test_venta_descuenta_stock(client, db, local_con_stock, root_token):
    local, prod, _ = local_con_stock

    r = client.post(
        f"/ventas/local/{local.id}",
        headers={"Authorization": f"Bearer {root_token}"},
        json={"items": [{"producto_id": prod.id, "cantidad": 3}]},
    )
    assert r.status_code == 201, f"Crear venta falló: {r.status_code} {r.text}"
    venta = r.json()
    assert venta["local_id"] == local.id
    assert len(venta["items"]) == 1
    assert Decimal(venta["items"][0]["cantidad"]) == Decimal("3.000")
    # total puede serializarse como string por Decimal; normalizamos
    assert float(venta["total"]) == 3000.0

    # El SQL crudo actualiza productos.stock; hay que expirar el ORM
    db.expire_all()
    prod_db = db.query(models.Producto).filter(models.Producto.id == prod.id).first()
    sl_db = db.query(models.StockLocal).filter(
        models.StockLocal.producto_id == prod.id,
        models.StockLocal.local_id == local.id,
    ).first()
    assert prod_db.stock == 7, f"stock global: {prod_db.stock}, esperaba 7"
    assert sl_db.cantidad == 7, f"stock local: {sl_db.cantidad}, esperaba 7"


def test_anular_venta_repone_stock(client, db, local_con_stock, root_token, gerente_token):
    local, prod, _ = local_con_stock

    # 1. Crear venta (root)
    r = client.post(
        f"/ventas/local/{local.id}",
        headers={"Authorization": f"Bearer {root_token}"},
        json={"items": [{"producto_id": prod.id, "cantidad": 3}]},
    )
    assert r.status_code == 201, f"Crear venta falló: {r.status_code} {r.text}"
    venta_id = r.json()["id"]

    # 2. Verificar stock descontado
    db.expire_all()
    sl_db = db.query(models.StockLocal).filter(
        models.StockLocal.producto_id == prod.id,
        models.StockLocal.local_id == local.id,
    ).first()
    assert sl_db.cantidad == 7

    # 3. Anular (gerente)
    r = client.post(
        f"/ventas/local/{local.id}/{venta_id}/anular",
        headers={"Authorization": f"Bearer {gerente_token}"},
        json={"motivo": "anulación de prueba S0-4"},
    )
    assert r.status_code == 200, f"Anular falló: {r.status_code} {r.text}"
    assert r.json()["anulada"] is True

    # 4. Verificar stock restaurado
    db.expire_all()
    prod_db = db.query(models.Producto).filter(models.Producto.id == prod.id).first()
    sl_db = db.query(models.StockLocal).filter(
        models.StockLocal.producto_id == prod.id,
        models.StockLocal.local_id == local.id,
    ).first()
    assert prod_db.stock == 10, f"stock global tras anular: {prod_db.stock}, esperaba 10"
    assert sl_db.cantidad == 10, f"stock local tras anular: {sl_db.cantidad}, esperaba 10"


def test_venta_stock_insuficiente(client, db, local_con_stock, root_token):
    local, prod, _ = local_con_stock

    r = client.post(
        f"/ventas/local/{local.id}",
        headers={"Authorization": f"Bearer {root_token}"},
        json={"items": [{"producto_id": prod.id, "cantidad": 100}]},
    )
    assert r.status_code == 400, f"Esperaba 400 por stock insuficiente, recibí {r.status_code}: {r.text}"
    assert "stock insuficiente" in r.json().get("detail", "").lower()

    # Verificar que NO se descontó nada (rollback implícito o no commit)
    db.expire_all()
    sl_db = db.query(models.StockLocal).filter(
        models.StockLocal.producto_id == prod.id,
        models.StockLocal.local_id == local.id,
    ).first()
    assert sl_db.cantidad == 10, f"stock local cambió pese al error: {sl_db.cantidad}"

# ── Tests con tenant SIN inventario (S1-4) ──────────────────────────────

@pytest.fixture()
def tenant_sin_inventario(db):
    """Tenant con plantilla 'Venta de productos' (inventario OFF)."""
    from app.core.seeds import seed_catalog
    from app.core.provisioning import provision_tenant
    from app.core import models_platform
    from app.core.tenant import bypass_tenant

    seed_catalog()
    r = provision_tenant(
        db,
        slug="polleria-ventas-test",
        nombre="Pollería Ventas Test",
        template_name="Venta de productos",
        admin_username="admin",
        admin_password="password-test-123",
    )
    yield r
    # Cleanup
    with bypass_tenant(db):
        from app import models as app_models
        # Borrar hijos primero
        for M in (app_models.VentaItem, app_models.Venta,
                  app_models.StockLocal, app_models.Producto,
                  app_models.Subcategoria, app_models.Categoria,
                  app_models.Usuario, app_models.Local):
            db.query(M).filter(M.tenant_id == r.tenant_id).delete()
        db.query(models_platform.TenantModule).filter(
            models_platform.TenantModule.tenant_id == r.tenant_id
        ).delete()
        db.query(models_platform.Tenant).filter(
            models_platform.Tenant.id == r.tenant_id
        ).delete()
        db.commit()


@pytest.fixture()
def polleria_token(client_real, tenant_sin_inventario):
    """Login como admin de la pollería, devuelve JWT."""
    r = client_real.post("/auth/login", data={
        "username": "admin",
        "password": "password-test-123",
        "negocio": "polleria-ventas-test",
    })
    assert r.status_code == 200, f"Login pollería falló: {r.text}"
    return r.json()["access_token"]


def test_venta_sin_inventario_no_descuenta_stock(
    client_real, db, tenant_sin_inventario, polleria_token
):
    """
    S1-4: tenant con inventario OFF → vender NO descuenta stock.
    El producto se crea con stock=0, no hay stock_local, y la venta no falla.
    """
    from app.core.tenant import as_tenant
    from app import models

    # Crear local + producto en el tenant de la pollería
    with as_tenant(db, tenant_sin_inventario.tenant_id):
        local = models.Local(nombre="Local Pollo", activo=True)
        db.add(local)
        db.flush()
        prod = models.Producto(
            nombre="Pollo entero", precio=3500, activo=True, stock=0,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)
        prod_id = prod.id
        local_id = local.id

    # Crear venta como admin de la pollería
    r = client_real.post(
        f"/ventas/local/{local_id}",
        headers={"Authorization": f"Bearer {polleria_token}"},
        json={"items": [{"producto_id": prod_id, "cantidad": 1}]},
    )
    assert r.status_code == 201, f"Venta falló: {r.status_code} {r.text}"

    # Verificar que el stock NO cambió (sigue 0, no -1)
    db.expire_all()
    with as_tenant(db, tenant_sin_inventario.tenant_id):
        prod_db = db.query(models.Producto).filter(
            models.Producto.id == prod_id
        ).first()
        sl_db = db.query(models.StockLocal).filter(
            models.StockLocal.producto_id == prod_id,
        ).first()

    assert prod_db.stock == 0, f"stock cambió: {prod_db.stock}, esperaba 0"
    assert sl_db is None, "stock_local no debería existir (inventario OFF)"


def test_anular_sin_inventario_no_repone_stock(
    client_real, db, tenant_sin_inventario, polleria_token
):
    """S1-4: tenant con inventario OFF → anular NO repone stock."""
    from app.core.tenant import as_tenant
    from app import models

    # Crear local + producto
    with as_tenant(db, tenant_sin_inventario.tenant_id):
        local = models.Local(nombre="Local Pollo", activo=True)
        db.add(local)
        db.flush()
        prod = models.Producto(
            nombre="Pollo entero", precio=3500, activo=True, stock=0,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)
        prod_id = prod.id
        local_id = local.id

    # Crear venta
    r = client_real.post(
        f"/ventas/local/{local_id}",
        headers={"Authorization": f"Bearer {polleria_token}"},
        json={"items": [{"producto_id": prod_id, "cantidad": 1}]},
    )
    assert r.status_code == 201
    venta_id = r.json()["id"]

    # Anular (gerente/root del tenant)
    r = client_real.post(
        f"/ventas/local/{local_id}/{venta_id}/anular",
        headers={"Authorization": f"Bearer {polleria_token}"},
        json={"motivo": "test"},
    )
    assert r.status_code == 200, f"Anular falló: {r.status_code} {r.text}"
    assert r.json()["anulada"] is True

    # Verificar que el stock NO cambió
    db.expire_all()
    with as_tenant(db, tenant_sin_inventario.tenant_id):
        prod_db = db.query(models.Producto).filter(
            models.Producto.id == prod_id
        ).first()
        sl_db = db.query(models.StockLocal).filter(
            models.StockLocal.producto_id == prod_id,
        ).first()

    assert prod_db.stock == 0
    assert sl_db is None


def test_ajustar_stock_sin_inventario_403(
    client_real, db, tenant_sin_inventario, polleria_token
):
    """S1-4: ajustar stock con inventario OFF → 403."""
    from app.core.tenant import as_tenant
    from app import models

    with as_tenant(db, tenant_sin_inventario.tenant_id):
        prod = models.Producto(
            nombre="Pollo entero", precio=3500, activo=True, stock=0,
        )
        db.add(prod)
        db.commit()
        db.refresh(prod)
        prod_id = prod.id

    r = client_real.post(
        f"/productos/{prod_id}/ajuste-stock",
        headers={"Authorization": f"Bearer {polleria_token}"},
        json={"cantidad": 10, "motivo": "test"},
    )
    assert r.status_code == 403, f"Esperaba 403, recibí {r.status_code}: {r.text}"
    assert "inventario" in r.json().get("detail", "").lower()



# ===========================================================================
# S1-4b: cantidades decimales (venta por kg)
# ===========================================================================

def test_venta_kg_total_redondeado(client, db, local_con_stock, root_token):
    """1,35 kg × $999,99 → ROUND_HALF_UP → $1349,99."""
    from decimal import Decimal
    local, prod, _ = local_con_stock
    prod.precio = Decimal("999.99")
    db.commit()

    r = client.post(
        f"/ventas/local/{local.id}",
        headers={"Authorization": f"Bearer {root_token}"},
        json={"items": [{"producto_id": prod.id, "cantidad": "1.35"}]},
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert Decimal(data["total"]) == Decimal("1349.99"), (
        f"total={data['total']!r}, esperaba 1349.99 (HALF_UP de 1349.9865)"
    )
    assert Decimal(data["items"][0]["cantidad"]) == Decimal("1.350")


def test_venta_kg_stock_decimal(client, db, local_con_stock, root_token):
    """Stock 10,000 − 1,350 = 8,650 (Decimal exacto)."""
    from decimal import Decimal
    local, prod, _ = local_con_stock
    r = client.post(
        f"/ventas/local/{local.id}",
        headers={"Authorization": f"Bearer {root_token}"},
        json={"items": [{"producto_id": prod.id, "cantidad": "1.35"}]},
    )
    assert r.status_code == 201
    db.expire_all()
    from app import models
    sl = db.query(models.StockLocal).filter_by(
        producto_id=prod.id, local_id=local.id
    ).one()
    assert Decimal(sl.cantidad) == Decimal("8.650"), (
        f"stock_local={sl.cantidad!r}, esperaba Decimal('8.650')"
    )


def test_venta_con_int_sigue_funcionando(client, db, local_con_stock, root_token):
    """Regresión: cantidad 2 (int) → guarda '2.000', total correcto."""
    from decimal import Decimal
    local, prod, _ = local_con_stock
    r = client.post(
        f"/ventas/local/{local.id}",
        headers={"Authorization": f"Bearer {root_token}"},
        json={"items": [{"producto_id": prod.id, "cantidad": 2}]},
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert Decimal(data["items"][0]["cantidad"]) == Decimal("2.000")
    assert Decimal(data["total"]) == Decimal("2000.00")
