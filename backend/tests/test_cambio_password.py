"""
test_cambio_password.py — Cambio de contraseña e invalidación de tokens.

El JWT lleva `pv` (password_version). Cambiar la clave sube la versión y los
tokens anteriores dan 401; un token sin `pv` vale 0.
"""
import pytest
from jose import jwt

from app.auth import ALGORITHM, SECRET_KEY, create_access_token
from app.core.tenant import LEGACY_TENANT_ID

NEGOCIO = "motorepuesto"
PASS = "clave-inicial-123"
NUEVA = "clave-nueva-45678"
OTRA = "otra-clave-91011"


@pytest.fixture(autouse=True)
def _seed(db):
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


@pytest.fixture()
def ana_id(make_usuario):
    return make_usuario(LEGACY_TENANT_ID, "ana", PASS, rol="vendedor").id


@pytest.fixture()
def boss_id(make_usuario):
    return make_usuario(LEGACY_TENANT_ID, "boss", PASS, rol="root").id


def _login_status(client, username, password):
    return client.post("/auth/login", data={
        "negocio": NEGOCIO, "username": username, "password": password,
    }).status_code


def _login(client, username, password):
    r = client.post("/auth/login", data={
        "negocio": NEGOCIO, "username": username, "password": password,
    })
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _cambiar(client, token, actual, nueva):
    return client.post(
        "/auth/change-password",
        json={"password_actual": actual, "password_nueva": nueva},
        headers=_h(token),
    )


def _me(client, token):
    return client.get("/auth/me", headers=_h(token)).status_code


def _claims(token):
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])


# ── Cambio propio ────────────────────────────────────────────────────────

def test_cambio_propio_mata_el_token_viejo_y_el_nuevo_funciona(client, ana_id):
    viejo = _login(client, "ana", PASS)
    assert _claims(viejo)["pv"] == 0
    assert _me(client, viejo) == 200

    r = _cambiar(client, viejo, PASS, NUEVA)
    assert r.status_code == 200, r.text
    nuevo = r.json()["access_token"]
    assert r.json()["usuario"]["username"] == "ana"
    assert _claims(nuevo)["pv"] == 1

    assert _me(client, viejo) == 401
    assert _me(client, nuevo) == 200
    assert _login_status(client, "ana", PASS) == 401
    assert _login_status(client, "ana", NUEVA) == 200


def test_dos_cambios_seguidos_matan_cada_token_anterior(client, ana_id):
    t0 = _login(client, "ana", PASS)
    t1 = _cambiar(client, t0, PASS, NUEVA).json()["access_token"]
    t2 = _cambiar(client, t1, NUEVA, OTRA).json()["access_token"]
    assert _claims(t2)["pv"] == 2
    assert _me(client, t0) == 401
    assert _me(client, t1) == 401
    assert _me(client, t2) == 200


def test_clave_actual_incorrecta_es_400_y_no_cambia_nada(client, ana_id):
    t = _login(client, "ana", PASS)
    r = _cambiar(client, t, "no-es-la-clave", NUEVA)
    assert r.status_code == 400
    assert "actual" in r.json()["detail"].lower()
    assert _me(client, t) == 200
    assert _login_status(client, "ana", PASS) == 200


def test_clave_nueva_corta_es_422_e_igual_a_la_actual_es_400(client, ana_id):
    t = _login(client, "ana", PASS)
    assert _cambiar(client, t, PASS, "corta").status_code == 422
    assert _cambiar(client, t, PASS, PASS).status_code == 400
    assert _me(client, t) == 200


def test_cambiar_clave_sin_autenticar_es_401(client, ana_id):
    r = client.post("/auth/change-password",
                    json={"password_actual": PASS, "password_nueva": NUEVA})
    assert r.status_code == 401


# ── Claim pv ─────────────────────────────────────────────────────────────

def test_token_sin_pv_vale_cero(client, ana_id):
    sin_pv = create_access_token({"sub": "ana", "tid": str(LEGACY_TENANT_ID), "rol": "vendedor"})
    assert _me(client, sin_pv) == 200
    # ...pero tras un cambio de clave ese mismo token deja de valer.
    t = _login(client, "ana", PASS)
    assert _cambiar(client, t, PASS, NUEVA).status_code == 200
    assert _me(client, sin_pv) == 401


def test_pv_distinto_o_invalido_es_401(client, ana_id):
    base = {"sub": "ana", "tid": str(LEGACY_TENANT_ID), "rol": "vendedor"}
    assert _me(client, create_access_token({**base, "pv": 5})) == 401
    assert _me(client, create_access_token({**base, "pv": "abc"})) == 401


# ── Reset por admin ──────────────────────────────────────────────────────

def test_reset_por_admin_mata_los_tokens_del_usuario_no_los_del_admin(client, ana_id, boss_id):
    ana = _login(client, "ana", PASS)
    boss = _login(client, "boss", PASS)

    r = client.patch(f"/usuarios/{ana_id}", json={"password": NUEVA}, headers=_h(boss))
    assert r.status_code == 200, r.text

    assert _me(client, ana) == 401
    assert _me(client, boss) == 200
    assert _login_status(client, "ana", NUEVA) == 200


def test_patch_sin_password_no_cierra_la_sesion(client, ana_id, boss_id):
    ana = _login(client, "ana", PASS)
    boss = _login(client, "boss", PASS)
    r = client.patch(f"/usuarios/{ana_id}", json={"nombre_real": "Ana Pérez"}, headers=_h(boss))
    assert r.status_code == 200, r.text
    assert _me(client, ana) == 200


def test_patch_con_la_misma_clave_no_cierra_la_sesion(client, ana_id, boss_id):
    ana = _login(client, "ana", PASS)
    boss = _login(client, "boss", PASS)
    r = client.patch(f"/usuarios/{ana_id}", json={"password": PASS}, headers=_h(boss))
    assert r.status_code == 200, r.text
    assert _me(client, ana) == 200


def test_admin_no_cambia_su_propia_clave_por_patch(client, boss_id):
    boss = _login(client, "boss", PASS)
    r = client.patch(f"/usuarios/{boss_id}", json={"password": NUEVA}, headers=_h(boss))
    assert r.status_code == 403
    assert _me(client, boss) == 200


def test_politica_de_largo_en_alta_y_en_patch(client, ana_id, boss_id):
    boss = _login(client, "boss", PASS)
    r = client.post("/usuarios/", json={"username": "nuevo", "password": "corta"}, headers=_h(boss))
    assert r.status_code == 422
    r = client.post("/usuarios/", json={"username": "nuevo", "password": "12345678"}, headers=_h(boss))
    assert r.status_code == 201, r.text
    r = client.patch(f"/usuarios/{ana_id}", json={"password": "corta"}, headers=_h(boss))
    assert r.status_code == 422
