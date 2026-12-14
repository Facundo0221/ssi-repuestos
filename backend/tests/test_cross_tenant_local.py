"""S1-3d: validación cross-tenant de local_id / categoria_id / producto_id.

Un usuario del tenant legacy no puede referenciar objetos de otro tenant: la API
responde 404 (no 403) para no revelar que existen.

Patrón: los datos de tenant_b se crean con as_tenant(db, tenant_b.id) y se vuelve
al legacy ANTES del request. Los negativos fijan el `detail` del 404 para que no
pasen por la razón equivocada; algunos endpoints tienen además un control positivo.
Si un status no es el esperado, _check muestra el contexto de tenant y de módulos.
"""
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.core.tenant import as_tenant, LEGACY_TENANT_ID
from app.models import Categoria, Local, Producto


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    """Tras el TRUNCATE por test el legacy queda sin tenant_modules: sin este seed
    todo endpoint gateado responde 403 module_disabled (mismo patrón que test_ventas.py).
    Al ser autouse corre antes que tenant_b, que copia template_modules."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _en_tenant(db, tenant_id, objeto):
    """Persiste `objeto` en el tenant dado, devuelve su id y vuelve al legacy."""
    as_tenant(db, tenant_id)
    db.add(objeto)
    db.commit()
    db.refresh(objeto)
    nuevo_id = objeto.id
    as_tenant(db, LEGACY_TENANT_ID)
    return nuevo_id


def _producto_en(db, tenant_id):
    return _en_tenant(db, tenant_id, Producto(
        nombre="Prod cross-tenant", precio=Decimal("100.00"), precio_costo=Decimal("50.00")))


def _local_en(db, tenant_id):
    return _en_tenant(db, tenant_id, Local(nombre="Local cross-tenant"))


def _categoria_en(db, tenant_id):
    return _en_tenant(db, tenant_id, Categoria(nombre="Categoria cross-tenant"))


def _check(r, db, esperado):
    """assert con diagnóstico: si el status no coincide, vuelca tenant/cache/módulos."""
    if r.status_code == esperado:
        return
    try:
        filas = db.execute(text(
            "SELECT tenant_id::text, status, count(*) FROM tenant_modules "
            "GROUP BY 1, 2 ORDER BY 1, 2")).fetchall()
        mods = [tuple(f) for f in filas]
    except Exception as e:  # diagnóstico best-effort
        mods = f"no disponible ({e})"
    raise AssertionError(
        f"esperado {esperado}, obtuve {r.status_code}: {r.text} | "
        f"tenant en sesion={db.info.get('tenant_id')} | "
        f"cache={db.info.get('_module_cache')} | tenant_modules={mods}")


# ── ajuste-stock ─────────────────────────────────────────────────────────────

def test_ajuste_stock_local_cross_tenant_404(client, db, gerente_token, tenant_b):
    prod_a = _producto_en(db, LEGACY_TENANT_ID)
    local_b = _local_en(db, tenant_b.id)
    antes = db.execute(text("SELECT count(*) FROM ajuste_stock")).scalar()
    r = client.post(f"/productos/{prod_a}/ajuste-stock",
                    json={"local_id": local_b, "cantidad": 5, "motivo": "test cross-tenant"},
                    headers=_headers(gerente_token))
    _check(r, db, 404)
    assert r.json()["detail"] == "Local no encontrado"
    assert db.execute(text("SELECT count(*) FROM ajuste_stock")).scalar() == antes


def test_ajuste_stock_local_propio_ok(client, db, gerente_token):
    prod_a = _producto_en(db, LEGACY_TENANT_ID)
    local_a = _local_en(db, LEGACY_TENANT_ID)
    r = client.post(f"/productos/{prod_a}/ajuste-stock",
                    json={"local_id": local_a, "cantidad": 5, "motivo": "control positivo"},
                    headers=_headers(gerente_token))
    _check(r, db, 200)


# ── importar ─────────────────────────────────────────────────────────────────

def _fila(local_id):
    return {"sku": "XT-001", "nombre": "Fila cross-tenant", "precio_costo": 10.5,
            "cantidad": 3, "local_id": local_id}


def test_importar_excel_fila_local_cross_tenant_404(client, db, gerente_token, tenant_b):
    local_b = _local_en(db, tenant_b.id)
    r = client.post("/importar/excel-fila", json=_fila(local_b), headers=_headers(gerente_token))
    _check(r, db, 404)
    assert r.json()["detail"] == "Local no encontrado"
    assert db.execute(text("SELECT count(*) FROM stock_local WHERE local_id = :l"),
                      {"l": local_b}).scalar() == 0


def test_importar_excel_fila_local_propio_ok(client, db, gerente_token):
    local_a = _local_en(db, LEGACY_TENANT_ID)
    r = client.post("/importar/excel-fila", json=_fila(local_a), headers=_headers(gerente_token))
    _check(r, db, 200)


def test_importar_pdf_local_cross_tenant_404(client, db, gerente_token, tenant_b):
    local_b = _local_en(db, tenant_b.id)
    r = client.post("/importar/pdf-factura",
                    files={"file": ("factura.pdf", b"%PDF-1.4 contenido de prueba", "application/pdf")},
                    data={"local_id": str(local_b)},
                    headers=_headers(gerente_token))
    _check(r, db, 404)
    assert r.json()["detail"] == "Local no encontrado"
    assert db.execute(text("SELECT count(*) FROM stock_local WHERE local_id = :l"),
                      {"l": local_b}).scalar() == 0


# ── usuarios ─────────────────────────────────────────────────────────────────

def _usuario_body(username, local_id):
    return {"username": username, "password": "Clave-Segura-123",
            "nombre_real": "Vendedor Test", "rol": "vendedor", "local_id": local_id}


def test_crear_usuario_local_cross_tenant_404(client, db, root_token, tenant_b):
    local_b = _local_en(db, tenant_b.id)
    r = client.post("/usuarios/", json=_usuario_body("vend.xtenant", local_b),
                    headers=_headers(root_token))
    _check(r, db, 404)
    assert r.json()["detail"] == "Local no encontrado"
    assert db.execute(text("SELECT count(*) FROM usuarios WHERE username = :u"),
                      {"u": "vend.xtenant"}).scalar() == 0


def test_crear_usuario_local_propio_ok(client, db, root_token):
    local_a = _local_en(db, LEGACY_TENANT_ID)
    r = client.post("/usuarios/", json=_usuario_body("vend.propio", local_a),
                    headers=_headers(root_token))
    _check(r, db, 201)


def test_patch_usuario_local_cross_tenant_404(client, db, root_token, tenant_b, make_usuario):
    vend = make_usuario(LEGACY_TENANT_ID, "vend.patch", "Clave-Segura-123", rol="vendedor")
    vend_id = vend.id
    local_b = _local_en(db, tenant_b.id)
    r = client.patch(f"/usuarios/{vend_id}", json={"local_id": local_b},
                     headers=_headers(root_token))
    _check(r, db, 404)
    assert r.json()["detail"] == "Local no encontrado"


# ── aplicar-margen (categoría) y stock-locales ───────────────────────────────

def test_aplicar_margen_categoria_cross_tenant_404(client, db, gerente_token, tenant_b):
    cat_b = _categoria_en(db, tenant_b.id)
    r = client.post("/productos/aplicar-margen",
                    json={"margen_pct": 40, "scope": "categoria", "categoria_id": cat_b},
                    headers=_headers(gerente_token))
    _check(r, db, 404)
    assert r.json()["detail"] == "Categoría no encontrada"


def test_stock_locales_producto_cross_tenant_404(client, db, gerente_token, tenant_b):
    prod_b = _producto_en(db, tenant_b.id)
    r = client.get(f"/productos/{prod_b}/stock-locales", headers=_headers(gerente_token))
    _check(r, db, 404)
    assert r.json()["detail"] == "Producto no encontrado"


def test_stock_locales_producto_propio_ok(client, db, gerente_token):
    prod_a = _producto_en(db, LEGACY_TENANT_ID)
    r = client.get(f"/productos/{prod_a}/stock-locales", headers=_headers(gerente_token))
    _check(r, db, 200)


# ── ventas: regresión (el endpoint ya valida el local por ORM) ───────────────

def test_venta_local_cross_tenant_404(client, db, gerente_token, tenant_b):
    prod_a = _producto_en(db, LEGACY_TENANT_ID)
    local_b = _local_en(db, tenant_b.id)
    antes = db.execute(text("SELECT count(*) FROM ventas")).scalar()
    r = client.post(f"/ventas/local/{local_b}",
                    json={"items": [{"producto_id": prod_a, "cantidad": 1}]},
                    headers=_headers(gerente_token))
    _check(r, db, 404)
    assert r.json()["detail"] == "Local no encontrado"
    assert db.execute(text("SELECT count(*) FROM ventas")).scalar() == antes
