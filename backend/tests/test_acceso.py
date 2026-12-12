"""
test_acceso.py — Tests de autenticación en endpoints (S0-2).

Verifica que los endpoints GET /locales/, GET /categorias/ y
GET /categorias/{id}/subcategorias exigen token (Depends(get_current_user)).

Regresión: si alguien quita el Depends(get_current_user) de locales.py,
estos tests fallan.
"""


import pytest


@pytest.fixture(autouse=True)
def _seed_modules_legacy(db):
    """S1-5: routers gateados con require_module devuelven 403 sin módulos.
    Seedea catálogo + tenant_modules ON para el legacy."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def test_locales_sin_token(client):
    r = client.get("/locales/")
    assert r.status_code == 401, f"Esperado 401, recibido {r.status_code}: {r.text}"


def test_locales_con_token(client, root_token):
    r = client.get("/locales/", headers={"Authorization": f"Bearer {root_token}"})
    assert r.status_code == 200, f"Esperado 200, recibido {r.status_code}: {r.text}"
    assert isinstance(r.json(), list)


def test_locales_token_invalido(client):
    r = client.get("/locales/", headers={"Authorization": "Bearer token_basura"})
    assert r.status_code == 401, f"Esperado 401, recibido {r.status_code}: {r.text}"


def test_categorias_sin_token(client):
    r = client.get("/categorias/")
    assert r.status_code == 401, f"Esperado 401, recibido {r.status_code}: {r.text}"


def test_categorias_con_token(client, root_token):
    r = client.get("/categorias/", headers={"Authorization": f"Bearer {root_token}"})
    assert r.status_code == 200, f"Esperado 200, recibido {r.status_code}: {r.text}"
    assert isinstance(r.json(), list)


def test_subcategorias_sin_token(client):
    r = client.get("/categorias/1/subcategorias")
    assert r.status_code == 401, f"Esperado 401, recibido {r.status_code}: {r.text}"


def test_subcategorias_con_token(client, root_token):
    """No hay categoría id=1 en DB vacía → 404. Lo importante es que NO sea 401."""
    r = client.get(
        "/categorias/1/subcategorias",
        headers={"Authorization": f"Bearer {root_token}"},
    )
    assert r.status_code in (200, 404), f"Esperado 200 o 404, recibido {r.status_code}: {r.text}"
    assert r.status_code != 401, "auth debería haber pasado"
