"""
test_ventas_medio_pago.py — B4-pre: medio de pago, subtotales redondeados y cierre por medio.

Usa el tenant legacy (12 modulos ON, incluidos inventario y medios_pago), igual que test_ventas.py.
"""
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app import models


@pytest.fixture(autouse=True)
def _seed(db):
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


@pytest.fixture()
def base(db):
    """Un local y una subcategoria. Los productos se crean con _producto()."""
    local = models.Local(nombre="Local Medio Pago", activo=True)
    cat = models.Categoria(nombre="Cat Medio Pago")
    db.add_all([local, cat])
    db.commit()
    db.refresh(local)
    db.refresh(cat)
    sub = models.Subcategoria(nombre="Sub Medio Pago", categoria_id=cat.id)
    db.add(sub)
    db.commit()
    db.refresh(sub)
    return local, sub


def _producto(db, base, nombre, precio):
    local, sub = base
    prod = models.Producto(
        nombre=nombre, precio=Decimal(precio), precio_costo=Decimal("0.50"),
        subcategoria_id=sub.id, activo=True, stock=10,
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)
    db.add(models.StockLocal(producto_id=prod.id, local_id=local.id, cantidad=10))
    db.commit()
    return prod


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _vender(client, token, local, items, **extra):
    return client.post(f"/ventas/local/{local.id}", headers=_h(token), json={"items": items, **extra})


def test_venta_con_medio_pago_valido(client, db, base, root_token):
    local, _ = base
    prod = _producto(db, base, "Prod MP", "1000")
    r = _vender(client, root_token, local, [{"producto_id": prod.id, "cantidad": 1}], medio_pago=" QR ")
    assert r.status_code == 201, r.text
    assert r.json()["medio_pago"] == "qr"  # se normaliza (minusculas, sin espacios)
    d = client.get(f"/ventas/local/{local.id}/{r.json()['id']}", headers=_h(root_token))
    assert d.json()["medio_pago"] == "qr"


def test_medio_pago_invalido_da_422(client, db, base, root_token):
    local, _ = base
    prod = _producto(db, base, "Prod MP", "1000")
    r = _vender(client, root_token, local, [{"producto_id": prod.id, "cantidad": 1}], medio_pago="cheque")
    assert r.status_code == 422, r.text
    assert "efectivo" in r.text  # el mensaje lista las opciones


def test_venta_sin_medio_pago_sigue_funcionando(client, db, base, root_token):
    """El POS del legacy no manda medio_pago: tiene que seguir andando."""
    local, _ = base
    prod = _producto(db, base, "Prod MP", "1000")
    r = _vender(client, root_token, local, [{"producto_id": prod.id, "cantidad": 1}])
    assert r.status_code == 201, r.text
    assert r.json()["medio_pago"] is None


def test_medio_pago_vacio_es_null(client, db, base, root_token):
    local, _ = base
    prod = _producto(db, base, "Prod MP", "1000")
    r = _vender(client, root_token, local, [{"producto_id": prod.id, "cantidad": 1}], medio_pago="")
    assert r.status_code == 201, r.text
    assert r.json()["medio_pago"] is None


def test_total_es_la_suma_de_los_subtotales_redondeados(client, db, base, root_token):
    """3 x (0,333 x 1,15 = 0,38295): cada subtotal vale 0,38; el total tiene que ser 1,14 (no 1,15)."""
    local, _ = base
    prod = _producto(db, base, "Pollo por kg", "1.15")
    item = {"producto_id": prod.id, "cantidad": "0.333"}
    r = _vender(client, root_token, local, [item, item, item])
    assert r.status_code == 201, r.text
    venta = r.json()
    subtotales = [Decimal(i["subtotal"]) for i in venta["items"]]
    assert subtotales == [Decimal("0.38")] * 3
    assert Decimal(venta["total"]) == Decimal("1.14")
    assert sum(subtotales) == Decimal(venta["total"])


def test_cierre_agrupa_por_medio_de_pago(client, db, base, root_token):
    from app.routers import ventas as ventas_router
    local, _ = base
    prod = _producto(db, base, "Prod MP", "1000")
    for cantidad, medio in ((1, "efectivo"), (2, "efectivo"), (1, "transferencia"), (1, None)):
        extra = {"medio_pago": medio} if medio else {}
        r = _vender(client, root_token, local, [{"producto_id": prod.id, "cantidad": cantidad}], **extra)
        assert r.status_code == 201, r.text

    hoy = ventas_router._ahora_ba().date().isoformat()
    r = client.get("/ventas/cierre-caja", params={"local_id": local.id, "fecha": hoy}, headers=_h(root_token))
    assert r.status_code == 200, r.text
    data = r.json()
    por_medio = data["por_medio_pago"]
    # orden: monto descendente y, a igual monto, por nombre
    assert [m["medio_pago"] for m in por_medio] == ["efectivo", "sin_especificar", "transferencia"]
    resumen = {m["medio_pago"]: (m["cantidad_ventas"], Decimal(m["monto_total"])) for m in por_medio}
    assert resumen == {
        "efectivo": (2, Decimal("3000")),
        "sin_especificar": (1, Decimal("1000")),
        "transferencia": (1, Decimal("1000")),
    }
    assert data["total_ventas"] == 4
    assert data["por_vendedor"], "por_vendedor se conserva"


def test_cierre_sin_fecha_usa_el_dia_de_buenos_aires(client, db, base, root_token, monkeypatch):
    """Antes usaba date.today() del servidor (UTC): de 21 a 24 hs en Argentina ya era 'mañana'."""
    from app.routers import ventas as ventas_router
    local, _ = base
    fijo = datetime(2026, 12, 24, 23, 30, tzinfo=ZoneInfo("America/Argentina/Buenos_Aires"))
    monkeypatch.setattr(ventas_router, "_ahora_ba", lambda: fijo)
    r = client.get("/ventas/cierre-caja", params={"local_id": local.id}, headers=_h(root_token))
    assert r.status_code == 200, r.text
    assert r.json()["fecha"] == "2026-12-24"
