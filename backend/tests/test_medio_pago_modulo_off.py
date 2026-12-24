"""Regresion de B4-pre: medio_pago con el modulo medios_pago OFF (template "Genérica")."""
import pytest

SLUG = "generica-test"
PASSWORD = "generica_test_password_12345"


@pytest.fixture(autouse=True)
def _seed(db):
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


@pytest.fixture()
def generica(db):
    from app.core.provisioning import provision_tenant
    provision_tenant(
        db, slug=SLUG, nombre="Generica (test)",
        template_name="Genérica",
        admin_username="admin", admin_password=PASSWORD,
    )
    return SLUG


def _login(client):
    r = client.post("/auth/login", data={"negocio": SLUG, "username": "admin", "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_medio_pago_con_modulo_off_da_403(db, generica, client_app_user):
    c = client_app_user
    h = _login(c)

    cfg = c.get("/tenant/config", headers=h).json()
    assert cfg["modules"]["medios_pago"] is False, "precondicion: la plantilla Genérica no tiene medios_pago"

    locales = c.get("/locales", headers=h).json()
    assert locales, "el tenant provisionado debe tener un local"
    local_id = locales[0]["id"]

    r = c.post("/productos/", headers=h, json={"nombre": "Producto", "precio": "1000", "precio_costo": "500"})
    assert r.status_code == 201, r.text
    items = [{"producto_id": r.json()["id"], "cantidad": 1}]

    r = c.post(f"/ventas/local/{local_id}", headers=h, json={"items": items, "medio_pago": "efectivo"})
    assert r.status_code == 403, r.text
    assert "medios de pago" in r.text.lower()

    # sin medio_pago la venta sigue funcionando
    r = c.post(f"/ventas/local/{local_id}", headers=h, json={"items": items})
    assert r.status_code == 201, r.text
    assert r.json()["medio_pago"] is None
