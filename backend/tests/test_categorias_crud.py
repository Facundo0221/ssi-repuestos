"""B3-pre: editar y eliminar categorias/subcategorias, y listar productos inactivos."""
import pytest


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _h(token):
    if isinstance(token, dict):
        return token
    return {"Authorization": f"Bearer {token}"}


def _categoria(client, token, nombre="Pollo"):
    r = client.post("/categorias/", json={"nombre": nombre}, headers=_h(token))
    assert r.status_code == 201, r.text
    return r.json()


def _sub(client, token, categoria_id, nombre="Entero"):
    datos = {"nombre": nombre, "categoria_id": categoria_id}
    r = client.post("/categorias/subcategorias", json=datos, headers=_h(token))
    assert r.status_code == 201, r.text
    return r.json()


def _producto(client, token, subcategoria_id, nombre="Pollo entero"):
    datos = {"nombre": nombre, "precio": "4500.00", "unidad": "kg", "subcategoria_id": subcategoria_id}
    r = client.post("/productos/", json=datos, headers=_h(token))
    assert r.status_code == 201, r.text
    return r.json()


def test_crear_categoria_y_subcategoria_con_nombre_vacio(client, gerente_token):
    r = client.post("/categorias/", json={"nombre": "   "}, headers=_h(gerente_token))
    assert r.status_code == 422
    cat = _categoria(client, gerente_token)
    r = client.post(
        "/categorias/subcategorias",
        json={"nombre": "", "categoria_id": cat["id"]},
        headers=_h(gerente_token),
    )
    assert r.status_code == 422


def test_editar_categoria(client, gerente_token):
    h = _h(gerente_token)
    cat = _categoria(client, gerente_token)
    ok = client.patch(f"/categorias/{cat['id']}", json={"nombre": "Aves"}, headers=h)
    assert ok.status_code == 200, ok.text
    assert ok.json()["nombre"] == "Aves"
    assert client.patch(f"/categorias/{cat['id']}", json={"nombre": None}, headers=h).status_code == 422
    assert client.patch(f"/categorias/{cat['id']}", json={"nombre": " "}, headers=h).status_code == 422
    assert client.patch("/categorias/999999", json={"nombre": "x"}, headers=h).status_code == 404


def test_eliminar_categoria_sin_productos_borra_sus_subcategorias(client, gerente_token):
    h = _h(gerente_token)
    cat = _categoria(client, gerente_token)
    _sub(client, gerente_token, cat["id"])
    assert client.delete(f"/categorias/{cat['id']}", headers=h).status_code == 204
    assert client.get(f"/categorias/{cat['id']}/subcategorias", headers=h).status_code == 404


def test_no_elimina_categoria_con_productos_activos_ni_inactivos(client, gerente_token):
    h = _h(gerente_token)
    cat = _categoria(client, gerente_token)
    sub = _sub(client, gerente_token, cat["id"])
    prod = _producto(client, gerente_token, sub["id"])
    assert client.delete(f"/categorias/{cat['id']}", headers=h).status_code == 400
    assert client.delete(f"/productos/{prod['id']}", headers=h).status_code == 204
    r = client.delete(f"/categorias/{cat['id']}", headers=h)
    assert r.status_code == 400
    assert "producto" in r.json()["detail"]


def test_subcategoria_editar_y_eliminar(client, gerente_token):
    h = _h(gerente_token)
    cat = _categoria(client, gerente_token)
    con_producto = _sub(client, gerente_token, cat["id"], "Con producto")
    vacia = _sub(client, gerente_token, cat["id"], "Vacia")
    _producto(client, gerente_token, con_producto["id"])

    ok = client.patch(f"/categorias/subcategorias/{vacia['id']}", json={"nombre": "Otra"}, headers=h)
    assert ok.status_code == 200 and ok.json()["nombre"] == "Otra"
    r = client.patch(f"/categorias/subcategorias/{vacia['id']}", json={"nombre": ""}, headers=h)
    assert r.status_code == 422
    assert client.delete(f"/categorias/subcategorias/{con_producto['id']}", headers=h).status_code == 400
    assert client.delete(f"/categorias/subcategorias/{vacia['id']}", headers=h).status_code == 204
    assert client.delete("/categorias/subcategorias/999999", headers=h).status_code == 404


def test_listar_productos_con_incluir_inactivos_y_reactivar(client, gerente_token):
    h = _h(gerente_token)
    pid = _producto(client, gerente_token, None)["id"]

    def ids(query=""):
        r = client.get(f"/productos/?limit=1000{query}", headers=h)
        assert r.status_code == 200, r.text
        return {p["id"]: p for p in r.json()}

    assert pid in ids()
    assert client.delete(f"/productos/{pid}", headers=h).status_code == 204
    assert pid not in ids()
    con_inactivos = ids("&incluir_inactivos=true")
    assert pid in con_inactivos
    assert con_inactivos[pid]["activo"] is False
    assert client.patch(f"/productos/{pid}", json={"activo": True}, headers=h).status_code == 200
    assert pid in ids()
