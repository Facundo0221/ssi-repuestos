"""GET /tenant/config: plan del tenant (B7 Locales)."""
import pytest
from sqlalchemy import text

from app.core import models_platform
from app.core.tenant import LEGACY_TENANT_ID, bypass_tenant

PWD_B = "test_gerente_b_password_12345"


@pytest.fixture(autouse=True)
def _seed(db):
    """El legacy y el catalogo se vacian por test; los planes tambien hay que cargarlos."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant, seed_plans
    seed_catalog()
    seed_legacy_tenant()
    seed_plans()
    return db


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _asignar_plan(db, code):
    """Pone (o saca, con None) el plan del tenant legacy. La asignacion real es manual (SQL) hasta S5."""
    with bypass_tenant(db):
        plan = None
        if code is not None:
            plan = db.query(models_platform.Plan).filter_by(code=code).one()
        tenant = db.get(models_platform.Tenant, LEGACY_TENANT_ID)
        tenant.plan_id = plan.id if plan else None
        db.commit()


def test_config_sin_plan(client, gerente_token):
    r = client.get("/tenant/config", headers=_auth(gerente_token))
    assert r.status_code == 200, r.text
    assert r.json()["plan"] is None


def test_config_plan_free_con_limites(client, db, gerente_token):
    _asignar_plan(db, "free")
    r = client.get("/tenant/config", headers=_auth(gerente_token))
    assert r.status_code == 200, r.text
    assert r.json()["plan"] == {
        "code": "free",
        "name": "Free",
        "limits": {"locales": 1, "usuarios": 2, "productos": 50},
    }


def test_config_plan_business_sin_tope(client, db, gerente_token):
    _asignar_plan(db, "business")
    r = client.get("/tenant/config", headers=_auth(gerente_token))
    assert r.status_code == 200, r.text
    plan = r.json()["plan"]
    assert plan["code"] == "business"
    assert plan["limits"] is None


def test_config_plan_no_se_filtra_a_otro_tenant(client, db, tenant_b, make_usuario, gerente_token):
    _asignar_plan(db, "free")
    make_usuario(tenant_b.id, "gerente_b", PWD_B)
    r = client.post("/auth/login", data={"negocio": "negocio-b", "username": "gerente_b", "password": PWD_B})
    assert r.status_code == 200, r.text
    token_b = r.json()["access_token"]

    rb = client.get("/tenant/config", headers=_auth(token_b))
    assert rb.status_code == 200, rb.text
    assert rb.json()["plan"] is None  # el plan del legacy no se ve desde otro negocio

    ra = client.get("/tenant/config", headers=_auth(gerente_token))
    assert ra.json()["plan"]["code"] == "free"


def test_app_user_puede_leer_plans(app_engine):
    """
    La app corre como app_user, no como postgres: los tests con `client` no detectan que le
    falte el permiso. Sin SELECT sobre `plans`, /tenant/config daria 500 en cuanto un tenant
    tenga plan asignado. Se lee con una conexion real de app_user.
    """
    with app_engine.connect() as conn:
        n = conn.execute(text("SELECT count(*) FROM plans")).scalar()
    assert n >= 0
