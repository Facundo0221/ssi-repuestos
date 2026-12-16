"""Track A: GET /tenant/config."""
import pytest

from app.core import models_platform
from app.core.tenant import bypass_tenant

MODULOS = [
    "usuarios", "auditoria", "catalogo", "locales", "inventario", "ventas",
    "cierre_caja", "reportes", "medios_pago", "historial_precios",
    "importacion", "compatibilidades",
]
PWD_B = "test_gerente_b_password_12345"


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    """Sin tenant_modules del legacy (TRUNCATE por test) todo daria False."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_config_legacy(client, gerente_token):
    r = client.get("/tenant/config", headers=_auth(gerente_token))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["tenant"]["slug"] == "motorepuesto"
    assert data["tenant"]["nombre"]
    assert data["usuario"]["rol"] == "gerente"
    assert {"username", "local_id"} <= set(data["usuario"])
    # El catalogo tiene mas de 12 modulos (20 hoy): el legacy tiene ON los 12 de MODULOS.
    assert set(MODULOS) <= set(data["modules"])
    assert all(isinstance(v, bool) for v in data["modules"].values())
    for m in MODULOS:
        assert data["modules"][m] is True, f"{m} deberia estar ON en el legacy"


def test_config_sin_auth(client):
    assert client.get("/tenant/config").status_code == 401


def test_config_token_invalido(client):
    r = client.get("/tenant/config", headers=_auth("not-a-jwt"))
    assert r.status_code == 401


def test_config_tenant_b_fail_closed_y_aislado(client, db, tenant_b, make_usuario, gerente_token):
    make_usuario(tenant_b.id, "gerente_b", PWD_B)
    r = client.post("/auth/login", data={"negocio": "negocio-b", "username": "gerente_b", "password": PWD_B})
    assert r.status_code == 200, r.text
    token_b = r.json()["access_token"]

    # Sin fila en tenant_modules el modulo debe salir False (fail-closed).
    with bypass_tenant(db):
        tm = (db.query(models_platform.TenantModule)
              .join(models_platform.Module, models_platform.Module.id == models_platform.TenantModule.module_id)
              .filter(models_platform.TenantModule.tenant_id == tenant_b.id,
                      models_platform.Module.name == "inventario")
              .first())
        assert tm is not None, "tenant_b no tenia inventario: el template cambio?"
        db.delete(tm)
        db.commit()

    rb = client.get("/tenant/config", headers=_auth(token_b))
    assert rb.status_code == 200, rb.text
    assert rb.json()["tenant"]["slug"] == "negocio-b"
    assert set(MODULOS) <= set(rb.json()["modules"])
    assert all(isinstance(v, bool) for v in rb.json()["modules"].values())
    assert rb.json()["modules"]["inventario"] is False

    # El legacy no se ve afectado.
    ra = client.get("/tenant/config", headers=_auth(gerente_token))
    assert ra.json()["modules"]["inventario"] is True
