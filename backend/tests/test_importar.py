"""
test_importar.py — Smoke tests de importación (hotfix post S1-2).

Contexto: S1-2 cambió UNIQUE(codigo_barras) por UNIQUE(tenant_id, codigo_barras)
y los INSERT de importar.py seguían con `ON CONFLICT (codigo_barras)`, que ya
no tiene constraint que lo respalde → Postgres rechaza el INSERT de todo
producto NUEVO.

Ojo con `upsert_productos`: captura las excepciones por producto y las
devuelve en `errores_db` en vez de levantarlas. Un test que solo mire "no dio
500" pasaría igual con el bug, por eso acá se afirma `errores_db == []`, que el
producto exista en la base y que el stock se haya sumado. Además, en Postgres
un statement fallido aborta la transacción: un solo producto nuevo rompía el
lote entero (incluidos los productos existentes).
"""
from decimal import Decimal

import pytest
from sqlalchemy import text

from app import models
from app.routers.importar import Prod, upsert_productos


@pytest.fixture(autouse=True)
def _seed_catalog_para_importar(db):
    """
    S1-4: los tests de importación necesitan que el tenant legacy tenga
    tenant_modules cargado (con `inventario` ON) para que
    is_module_enabled() devuelva True y _upsert_stock_local() haga su trabajo.
    """
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _prod(codigo, nombre="Producto importado", cantidad=3, precio="100.00"):
    return Prod(
        codigo=codigo, nombre=nombre, cantidad=Decimal(cantidad),
        precio_unitario=Decimal(precio), descuento=Decimal("0"),
    )


@pytest.fixture()
def local(db):
    l = models.Local(nombre="Local importación", activo=True)
    db.add(l)
    db.commit()
    db.refresh(l)
    return l


def _fila(db, codigo):
    """(precio, stock) del producto con ese código, o None."""
    db.expire_all()
    p = db.query(models.Producto).filter(models.Producto.codigo_barras == codigo).first()
    return None if p is None else (p.precio, p.stock)


def _stock_local(db, codigo, local_id):
    p = db.query(models.Producto).filter(models.Producto.codigo_barras == codigo).one()
    return db.execute(
        text("SELECT cantidad FROM stock_local WHERE producto_id = :p AND local_id = :l"),
        {"p": p.id, "l": local_id},
    ).scalar()


# ── upsert_productos (ruta PDF) ──────────────────────────────────────────

def test_upsert_producto_nuevo_se_inserta_sin_errores(db, local, gerente_user):
    res = upsert_productos([_prod("NUEVO-1", cantidad=4)], db, gerente_user.id)

    assert res["errores_db"] == [], res["errores_db"]
    assert res["insertados"] == ["NUEVO-1"]
    precio, stock = _fila(db, "NUEVO-1")
    assert precio == Decimal("100.00")
    assert stock == 4
    assert _stock_local(db, "NUEVO-1", local.id) == 4


def test_upsert_producto_nuevo_nace_en_el_tenant_de_la_sesion(db, local, gerente_user):
    upsert_productos([_prod("NUEVO-T")], db, gerente_user.id)
    p = db.query(models.Producto).filter_by(codigo_barras="NUEVO-T").one()
    assert p.tenant_id == gerente_user.tenant_id


def test_upsert_lote_mixto_no_se_aborta(db, local, gerente_user):
    """
    Existente con precio distinto + dos nuevos en el mismo lote. Antes del fix,
    el primer INSERT nuevo abortaba la transacción y se perdía todo el lote.
    """
    upsert_productos([_prod("EXISTE", precio="100.00", cantidad=2)], db, gerente_user.id)

    res = upsert_productos(
        [
            _prod("EXISTE", precio="150.00", cantidad=1),   # actualiza precio + suma stock
            _prod("NUEVO-A", cantidad=5),
            _prod("NUEVO-B", cantidad=7),
        ],
        db, gerente_user.id,
    )

    assert res["errores_db"] == [], res["errores_db"]
    assert res["actualizados"] == ["EXISTE"]
    assert sorted(res["insertados"]) == ["NUEVO-A", "NUEVO-B"]
    assert _fila(db, "EXISTE") == (Decimal("150.00"), 3)
    assert _fila(db, "NUEVO-A") == (Decimal("100.00"), 5)
    assert _fila(db, "NUEVO-B") == (Decimal("100.00"), 7)

    historial = db.execute(text(
        "SELECT precio_anterior, precio_nuevo FROM precio_historial"
    )).all()
    assert len(historial) == 1
    assert (historial[0][0], historial[0][1]) == (Decimal("100.00"), Decimal("150.00"))


def test_upsert_mismo_producto_dos_veces_suma_stock_sin_duplicar(db, local, gerente_user):
    upsert_productos([_prod("DUP", cantidad=2)], db, gerente_user.id)
    res = upsert_productos([_prod("DUP", cantidad=3)], db, gerente_user.id)

    assert res["errores_db"] == []
    assert res["sin_cambio"] == ["DUP"]
    assert db.query(models.Producto).filter_by(codigo_barras="DUP").count() == 1
    assert _fila(db, "DUP")[1] == 5


# ── POST /importar/excel-fila (ruta Excel) ───────────────────────────────

def _excel(client, token, **fila):
    return client.post("/importar/excel-fila",
                       headers={"Authorization": f"Bearer {token}"}, json=fila)


def test_excel_fila_producto_nuevo_no_da_500(client, db, local, gerente_token):
    r = _excel(client, gerente_token, sku="XLS-1", nombre="Fila nueva",
               precio_costo=250.5, cantidad=6)
    assert r.status_code == 200, r.text
    assert r.json() == {"sku": "XLS-1", "accion": "insertado", "stock_nuevo": 6}
    assert _fila(db, "XLS-1") == (Decimal("250.50"), 6)


def test_excel_fila_existente_con_precio_distinto_actualiza(client, db, local, gerente_token):
    assert _excel(client, gerente_token, sku="XLS-2", nombre="Fila",
                  precio_costo=100, cantidad=2).status_code == 200

    r = _excel(client, gerente_token, sku="XLS-2", nombre="Fila",
               precio_costo=120, cantidad=3)
    assert r.status_code == 200, r.text
    assert r.json()["accion"] == "actualizado"
    assert r.json()["stock_nuevo"] == 5
    assert _fila(db, "XLS-2") == (Decimal("120.00"), 5)


def test_excel_fila_existente_mismo_precio_es_sin_cambio(client, db, local, gerente_token):
    _excel(client, gerente_token, sku="XLS-3", nombre="Fila", precio_costo=100, cantidad=2)
    r = _excel(client, gerente_token, sku="XLS-3", nombre="Fila", precio_costo=100, cantidad=4)
    assert r.status_code == 200
    assert r.json() == {"sku": "XLS-3", "accion": "sin_cambio", "stock_nuevo": 6}
