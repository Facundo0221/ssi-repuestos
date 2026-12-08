"""
test_ventas.py — Smoke tests de ventas (S0-2 / S0-4.5).

Verifica:
- Crear una venta descuenta stock (local y global).
- Anular una venta repone stock (local y global).
- Vender más cantidad que el stock disponible → 400.

No testea reportes ni cierre de caja (fuera del alcance de S0-4.5).
"""
import pytest

from app import models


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
    assert venta["items"][0]["cantidad"] == 3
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
