"""
test_cierre_caja_modulo.py — B6a: /ventas/cierre-caja exige el modulo `cierre_caja` ademas de `ventas`.
"""
from datetime import date

import pytest

from app.core.provisioning import provision_tenant

PASSWORD = "Admin-Test-2026!"


@pytest.fixture(autouse=True)
def _seed(db):
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _headers_y_local(client, db, slug, template):
    provision_tenant(
        db, slug=slug, nombre=slug, template_name=template,
        admin_username="admin", admin_password=PASSWORD,
    )
    db.commit()
    r = client.post("/auth/login", data={"negocio": slug, "username": "admin", "password": PASSWORD})
    assert r.status_code == 200, r.text
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    locales = client.get("/locales/", headers=headers)
    assert locales.status_code == 200, locales.text
    return headers, locales.json()[0]["id"]


def test_cierre_caja_con_modulo_apagado_da_403(client, db):
    headers, local_id = _headers_y_local(client, db, "cierre-off", "Genérica")
    r = client.get(
        "/ventas/cierre-caja",
        params={"local_id": local_id, "fecha": date.today().isoformat()},
        headers=headers,
    )
    assert r.status_code == 403, r.text


def test_cierre_caja_con_modulo_encendido_responde(client, db):
    headers, local_id = _headers_y_local(client, db, "cierre-on", "Venta de productos")
    r = client.get(
        "/ventas/cierre-caja",
        params={"local_id": local_id, "fecha": date.today().isoformat()},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["total_ventas"] == 0
    assert cuerpo["ventas_anuladas"] == 0
    assert cuerpo["por_vendedor"] == []
    assert cuerpo["por_medio_pago"] == []
