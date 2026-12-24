"""
test_ventas_historial.py — B5a: nombres en las respuestas de ventas y filtro de fecha en hora de Buenos Aires.
"""
from datetime import datetime, timezone
from decimal import Decimal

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
    local = models.Local(nombre="Local Historial", activo=True)
    cat = models.Categoria(nombre="Cat Historial")
    db.add_all([local, cat])
    db.commit()
    db.refresh(local)
    db.refresh(cat)
    sub = models.Subcategoria(nombre="Sub Historial", categoria_id=cat.id)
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


def test_listado_y_creacion_traen_nombres(client, db, base, root_token):
    local, _ = base
    prod = _producto(db, base, "Pollo por kg", "1000")
    r = client.post(f"/ventas/local/{local.id}", headers=_h(root_token),
                    json={"items": [{"producto_id": prod.id, "cantidad": 2}]})
    assert r.status_code == 201, r.text
    creada = r.json()
    assert creada["local_nombre"] == "Local Historial"
    assert creada["vendedor_nombre"]
    assert creada["items"][0]["producto_nombre"] == "Pollo por kg"

    lista = client.get(f"/ventas/local/{local.id}", headers=_h(root_token)).json()
    assert len(lista) == 1
    assert lista[0]["local_nombre"] == "Local Historial"
    assert lista[0]["vendedor_nombre"] == creada["vendedor_nombre"]
    assert lista[0]["items"][0]["producto_nombre"] == "Pollo por kg"


def test_filtro_de_fecha_usa_el_dia_de_buenos_aires(client, db, base, root_token):
    """23:30 del 24/12 en Buenos Aires son las 02:30 UTC del 25/12: es una venta del 24."""
    local, _ = base
    db.add(models.Venta(
        local_id=local.id, total=Decimal("100.00"),
        creado_en=datetime(2026, 12, 25, 2, 30, tzinfo=timezone.utc),
    ))
    db.commit()

    def cantidad(**params):
        r = client.get(f"/ventas/local/{local.id}", params=params, headers=_h(root_token))
        assert r.status_code == 200, r.text
        return len(r.json())

    assert cantidad(fecha_desde="2026-12-24", fecha_hasta="2026-12-24") == 1
    assert cantidad(fecha_hasta="2026-12-24") == 1
    assert cantidad(fecha_desde="2026-12-25") == 0
