"""B3a: cantidades decimales en los schemas de producto y guardas del PATCH."""
from decimal import Decimal

import pytest

from app import schemas


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    """El TRUNCATE por test borra el catalogo: sin esto, require_module devuelve 403."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _h(token):
    if isinstance(token, dict):
        return token
    return {"Authorization": f"Bearer {token}"}


def _crear(client, token, **extra):
    datos = {"nombre": "Pollo entero", "precio": "4500.00", "unidad": "kg"}
    datos.update(extra)
    return client.post("/productos/", json=datos, headers=_h(token))


def test_schemas_aceptan_cantidades_decimales():
    base = {"nombre": "Pollo", "precio": 100}
    assert schemas.ProductoCreate(**base, stock=Decimal("1.5")).stock == 1.5
    minimo = schemas.ProductoMinimo(
        id=1, nombre="x", precio=1, stock=Decimal("12.500"), stock_local=Decimal("2.250")
    )
    assert minimo.stock == 12.5
    assert minimo.stock_local == 2.25
    top = schemas.ProductoTopVentas(
        producto_id=1, nombre="x", cantidad_vendida=Decimal("1.5"), monto_total=1, ganancia_bruta=1
    )
    assert top.cantidad_vendida == 1.5


def test_schemas_rechazan_negativos():
    base = {"nombre": "Pollo", "precio": 100}
    with pytest.raises(ValueError):
        schemas.ProductoCreate(nombre="Pollo", precio=-1)
    with pytest.raises(ValueError):
        schemas.ProductoCreate(**base, stock_minimo=-1)
    with pytest.raises(ValueError):
        schemas.ProductoUpdate(precio_oferta=-5)


def test_crear_y_listar_con_stock_decimal(db, client, gerente_token):
    r = _crear(client, gerente_token, stock=1.5, stock_minimo=0.5)
    assert r.status_code == 201, r.text
    assert r.json()["stock"] == 1.5
    lista = client.get("/productos/?limit=1000", headers=_h(gerente_token))
    assert lista.status_code == 200, lista.text
    fila = [p for p in lista.json() if p["id"] == r.json()["id"]][0]
    assert fila["stock"] == 1.5
    assert fila["stock_minimo"] == 0.5


def test_dos_productos_con_codigo_vacio(db, client, gerente_token):
    a = _crear(client, gerente_token, nombre="A", codigo_barras="")
    b = _crear(client, gerente_token, nombre="B", codigo_barras="  ")
    assert a.status_code == 201, a.text
    assert b.status_code == 201, b.text
    assert a.json()["codigo_barras"] is None
    assert b.json()["codigo_barras"] is None


def test_crear_con_precio_negativo(db, client, gerente_token):
    r = _crear(client, gerente_token, precio="-1")
    assert r.status_code == 422


def test_patch_codigo_repetido_da_400(db, client, gerente_token):
    a = _crear(client, gerente_token, nombre="A", codigo_barras="111")
    b = _crear(client, gerente_token, nombre="B", codigo_barras="222")
    assert a.status_code == 201 and b.status_code == 201
    choque = client.patch(
        f"/productos/{b.json()['id']}", json={"codigo_barras": "111"}, headers=_h(gerente_token)
    )
    assert choque.status_code == 400
    propio = client.patch(
        f"/productos/{b.json()['id']}", json={"codigo_barras": "222"}, headers=_h(gerente_token)
    )
    assert propio.status_code == 200


def test_patch_null_en_obligatorios_y_borrado_de_oferta(db, client, gerente_token):
    r = _crear(client, gerente_token, precio_oferta="3000.00")
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    assert client.patch(f"/productos/{pid}", json={"precio": None}, headers=_h(gerente_token)).status_code == 422
    assert client.patch(f"/productos/{pid}", json={"precio": "-1"}, headers=_h(gerente_token)).status_code == 422
    ok = client.patch(f"/productos/{pid}", json={"precio_oferta": None}, headers=_h(gerente_token))
    assert ok.status_code == 200, ok.text
    assert ok.json()["precio_oferta"] is None
