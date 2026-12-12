"""
test_auth_login.py — Login por código de negocio y JWT con tenant (S1-3a).

Cubre:
- Login con `negocio` (slug) + usuario + contraseña; el token trae `tid`.
- Mensaje único (401) para negocio / usuario / contraseña incorrectos.
- Mismo username en dos tenants: cada uno entra solo a su negocio.
- Negocio suspendido: 403 con credenciales válidas, 401 genérico con inválidas.
- get_current_user: token sin `tid`, con tid inexistente, de un negocio
  suspendido o con usuario de otro tenant → 401.
- Catálogo público por `?negocio=`.
"""
import uuid

import pytest
from jose import jwt

from app import models
from app.auth import ALGORITHM, SECRET_KEY, create_access_token
from app.core import models_platform
from app.core.tenant import LEGACY_TENANT_ID, as_tenant, bypass_tenant

PASS_A = "password_a_largo_12345"
PASS_B = "password_b_largo_12345"
GENERICO = "Negocio, usuario o contraseña incorrectos"


def _post(client, negocio, username, password):
    data = {"username": username, "password": password}
    if negocio is not None:
        data["negocio"] = negocio
    return client.post("/auth/login", data=data)


@pytest.fixture()
def usuarios(db, tenant_b, make_usuario):
    make_usuario(LEGACY_TENANT_ID, "ana", PASS_A, nombre="Ana de A")
    make_usuario(tenant_b.id, "ana", PASS_B, nombre="Ana de B")  # mismo username
    return tenant_b


# ── Login ────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _seed_modules_legacy(db):
    """S1-5: routers gateados con require_module devuelven 403 sin módulos.
    test_auth_login pega a /productos en un test → necesita catálogo seedeado."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def test_login_ok_y_token_con_tid(client, usuarios):
    r = _post(client, "motorepuesto", "ana", PASS_A)
    assert r.status_code == 200, r.text
    claims = jwt.decode(r.json()["access_token"], SECRET_KEY, algorithms=[ALGORITHM])
    assert claims["sub"] == "ana"
    assert claims["tid"] == str(LEGACY_TENANT_ID)
    assert r.json()["usuario"]["nombre_real"] == "Ana de A"


def test_login_slug_sin_distinguir_mayusculas_ni_espacios(client, usuarios):
    assert _post(client, "  MotoRepuesto ", "ana", PASS_A).status_code == 200


def test_login_sin_negocio_es_422(client, usuarios):
    assert _post(client, None, "ana", PASS_A).status_code == 422


def test_login_mensaje_unico_para_todos_los_fallos(client, usuarios):
    negocio_malo = _post(client, "no-existe", "ana", PASS_A)
    usuario_malo = _post(client, "motorepuesto", "nadie", PASS_A)
    pass_mala = _post(client, "motorepuesto", "ana", "incorrecta_123456")
    for r in (negocio_malo, usuario_malo, pass_mala):
        assert r.status_code == 401
        assert r.json()["detail"] == GENERICO


def test_mismo_username_en_dos_tenants_cada_uno_entra_a_su_negocio(client, usuarios):
    ra = _post(client, "motorepuesto", "ana", PASS_A)
    rb = _post(client, "negocio-b", "ana", PASS_B)
    assert ra.status_code == rb.status_code == 200
    assert ra.json()["usuario"]["nombre_real"] == "Ana de A"
    assert rb.json()["usuario"]["nombre_real"] == "Ana de B"

    # La contraseña de un negocio no sirve en el otro.
    assert _post(client, "motorepuesto", "ana", PASS_B).status_code == 401
    assert _post(client, "negocio-b", "ana", PASS_A).status_code == 401

    # /auth/me devuelve el usuario del tenant del token.
    me_b = client.get("/auth/me", headers={"Authorization": f"Bearer {rb.json()['access_token']}"})
    assert me_b.json()["nombre_real"] == "Ana de B"


def test_negocio_suspendido(client, db, usuarios):
    with bypass_tenant(db):
        t = db.get(models_platform.Tenant, usuarios.id)
        t.status = "suspended"
        db.commit()

    # Credenciales válidas → se le avisa; inválidas → mensaje genérico.
    r = _post(client, "negocio-b", "ana", PASS_B)
    assert r.status_code == 403 and "suspendido" in r.json()["detail"].lower()
    r = _post(client, "negocio-b", "ana", "incorrecta_123456")
    assert r.status_code == 401 and r.json()["detail"] == GENERICO


# ── get_current_user ─────────────────────────────────────────────────────

def _h(token):
    return {"Authorization": f"Bearer {token}"}


def test_token_sin_tid_es_rechazado(client, usuarios):
    """Los tokens emitidos antes de S1-3a no traen tid y dejan de valer."""
    viejo = create_access_token({"sub": "ana", "rol": "gerente"})
    assert client.get("/auth/me", headers=_h(viejo)).status_code == 401


def test_token_con_tid_inexistente_o_invalido(client, usuarios):
    t1 = create_access_token({"sub": "ana", "tid": str(uuid.uuid4())})
    t2 = create_access_token({"sub": "ana", "tid": "no-es-un-uuid"})
    assert client.get("/auth/me", headers=_h(t1)).status_code == 401
    assert client.get("/auth/me", headers=_h(t2)).status_code == 401


def test_token_de_tenant_ajeno_para_usuario_que_no_existe_ahi(client, db, usuarios, make_usuario):
    """'solo_a' existe en A; un token con sub='solo_a' y tid=B no debe autenticar."""
    make_usuario(LEGACY_TENANT_ID, "solo_a", PASS_A)
    falso = create_access_token({"sub": "solo_a", "tid": str(usuarios.id)})
    assert client.get("/auth/me", headers=_h(falso)).status_code == 401


def test_token_de_negocio_suspendido_deja_de_valer(client, db, usuarios):
    token = _post(client, "negocio-b", "ana", PASS_B).json()["access_token"]
    assert client.get("/auth/me", headers=_h(token)).status_code == 200

    with bypass_tenant(db):
        db.get(models_platform.Tenant, usuarios.id).status = "suspended"
        db.commit()

    r = client.get("/auth/me", headers=_h(token))
    assert r.status_code == 401 and r.json()["detail"] == "Negocio suspendido"


def test_token_valido_sin_auth_header_es_401(client, usuarios):
    assert client.get("/auth/me").status_code == 401


# ── Catálogo público por negocio ─────────────────────────────────────────

def _producto(db, tenant_id, nombre, stock=5, activo=True):
    with as_tenant(db, tenant_id):
        db.add(models.Producto(nombre=nombre, precio=10, stock=stock, activo=activo))
        db.commit()


def test_publico_requiere_negocio(client, usuarios):
    assert client.get("/productos/publico").status_code == 422


def test_publico_negocio_inexistente_404(client, usuarios):
    assert client.get("/productos/publico", params={"negocio": "no-existe"}).status_code == 404


def test_publico_solo_muestra_el_negocio_pedido(client, db, usuarios):
    _producto(db, LEGACY_TENANT_ID, "Visible en A")
    _producto(db, usuarios.id, "Visible en B")
    ra = client.get("/productos/publico", params={"negocio": "motorepuesto"})
    rb = client.get("/productos/publico", params={"negocio": "negocio-b"})
    assert [p["nombre"] for p in ra.json()] == ["Visible en A"]
    assert [p["nombre"] for p in rb.json()] == ["Visible en B"]


def test_publico_negocio_suspendido_404(client, db, usuarios):
    with bypass_tenant(db):
        db.get(models_platform.Tenant, usuarios.id).status = "suspended"
        db.commit()
    assert client.get("/productos/publico", params={"negocio": "negocio-b"}).status_code == 404


# ── Una sesión nueva por request (como producción) ───────────────────────

def test_request_con_sesion_nueva_toma_el_tenant_del_token(db, client_real, usuarios):
    """
    Cada request arranca sin tenant: get_current_user debe fijarlo desde el
    token. Cada negocio ve solo sus productos y su propio usuario.
    """
    _producto(db, LEGACY_TENANT_ID, "Producto de A")
    _producto(db, usuarios.id, "Producto de B")

    ta = _post(client_real, "motorepuesto", "ana", PASS_A).json()["access_token"]
    tb = _post(client_real, "negocio-b", "ana", PASS_B).json()["access_token"]

    assert client_real.get("/auth/me", headers=_h(ta)).json()["nombre_real"] == "Ana de A"
    assert client_real.get("/auth/me", headers=_h(tb)).json()["nombre_real"] == "Ana de B"

    la = client_real.get("/productos/", headers=_h(ta)).json()
    lb = client_real.get("/productos/", headers=_h(tb)).json()
    assert [p["nombre"] for p in la] == ["Producto de A"]
    assert [p["nombre"] for p in lb] == ["Producto de B"]


def test_request_con_sesion_nueva_publico_por_negocio(db, client_real, usuarios):
    _producto(db, usuarios.id, "Publico de B")
    r = client_real.get("/productos/publico", params={"negocio": "negocio-b"})
    assert [p["nombre"] for p in r.json()] == ["Publico de B"]
