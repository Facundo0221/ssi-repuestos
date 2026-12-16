"""Regresion del flujo de una polleria (template "Venta de productos").

Provisiona un tenant fresco con el mismo provision_tenant() del CLI y corre el flujo
con client_app_user: RLS activa, como en produccion. Detecta cambios accidentales en
el template, en require_module, en /tenant/config, en RLS o en la venta por kg.
"""
from decimal import Decimal

import pytest
from sqlalchemy import text

SLUG = "pollo-juan-test"
PASSWORD = "pollo_test_password_12345"

MODULOS_ON = {
    "usuarios", "auditoria", "catalogo", "cierre_caja",
    "locales", "medios_pago", "reportes", "ventas",
}


@pytest.fixture(autouse=True)
def _seed(db):
    """El TRUNCATE por test borra el catalogo: hace falta para provisionar."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


@pytest.fixture()
def polleria(db):
    from app.core.provisioning import provision_tenant
    provision_tenant(
        db, slug=SLUG, nombre="Polleria Juan (test)",
        template_name="Venta de productos",
        admin_username="admin", admin_password=PASSWORD,
    )
    return SLUG


def _login(client):
    r = client.post("/auth/login", data={"negocio": SLUG, "username": "admin", "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _crear_pollo(client, headers):
    r = client.post("/productos/", headers=headers, json={
        "nombre": "Pollo entero", "precio": "3500", "precio_costo": "2000", "unidad": "kg",
    })
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_polleria_modulos_exactos(polleria, client_app_user):
    """El template deja ON exactamente 8 modulos (el resto de los 20, OFF)."""
    r = client_app_user.get("/tenant/config", headers=_login(client_app_user))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["tenant"]["slug"] == SLUG
    assert {m for m, on in data["modules"].items() if on} == MODULOS_ON


def test_polleria_vende_kg_sin_tocar_stock_y_anula(db, polleria, client_app_user):
    c = client_app_user
    h = _login(c)

    # locales ON + inventario OFF: /locales responde y hay un unico local "Principal"
    # (sin esto el selector de venta del frontend queda vacio).
    r = c.get("/locales", headers=h)
    assert r.status_code == 200, r.text
    locales = r.json()
    assert [l["nombre"] for l in locales] == ["Principal"]
    local_id = locales[0]["id"]

    pid = _crear_pollo(c, h)

    r = c.post(f"/ventas/local/{local_id}", headers=h,
               json={"items": [{"producto_id": pid, "cantidad": "1.5"}]})
    assert r.status_code == 201, r.text
    venta = r.json()
    assert Decimal(str(venta["total"])) == Decimal("5250.00")
    assert Decimal(str(venta["items"][0]["cantidad"])) == Decimal("1.5")

    def _stock():
        prod = db.execute(text("SELECT stock FROM productos WHERE id = :p"), {"p": pid}).scalar()
        loc = db.execute(text("SELECT COALESCE(SUM(cantidad), 0) FROM stock_local WHERE producto_id = :p"),
                         {"p": pid}).scalar()
        return prod, loc

    assert _stock() == (0, 0), "inventario OFF: la venta no debe tocar el stock"

    r = c.post(f"/ventas/local/{local_id}/{venta['id']}/anular", headers=h, json={"motivo": "prueba"})
    assert r.status_code == 200, r.text
    assert r.json()["anulada"] is True
    assert _stock() == (0, 0), "inventario OFF: anular no debe reponer stock"


def test_polleria_aislada_del_legacy(db, polleria, client_app_user):
    from app.core.tenant import LEGACY_TENANT_ID, as_tenant
    from app.models import Producto

    as_tenant(db, LEGACY_TENANT_ID)
    db.add(Producto(nombre="Filtro legacy", precio=Decimal("100.00"),
                    precio_costo=Decimal("50.00"), stock=Decimal("0")))
    db.commit()

    c = client_app_user
    h = _login(c)

    r = c.get("/productos/", headers=h)
    assert r.status_code == 200, r.text
    assert r.json() == [], "la polleria no debe ver productos del legacy"

    pid = _crear_pollo(c, h)
    tenant_pol = db.execute(text("SELECT id FROM tenants WHERE slug = :s"), {"s": SLUG}).scalar()
    duenio = db.execute(text("SELECT tenant_id FROM productos WHERE id = :p"), {"p": pid}).scalar()
    assert str(duenio) == str(tenant_pol)
    assert db.execute(text("SELECT COUNT(*) FROM productos WHERE nombre = 'Filtro legacy' AND tenant_id = :t"),
                      {"t": tenant_pol}).scalar() == 0
