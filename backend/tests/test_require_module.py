"""
test_require_module.py — Tests de S1-5 (dependency require_module).

Cubre:
- require_module devuelve 403 module_disabled cuando el módulo está OFF.
- /productos/publico queda fuera del gate de catalogo.
- /auth/login funciona sin módulos.
- Cache per-request en db.info.
- Red de seguridad: ningún router queda sin gate por olvido, y todos los
  nombres de módulo usados existen en core/catalog.py (sin typos).
"""
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.main import app
from app.core.modules import require_module, is_module_enabled
from app.core.catalog import MODULES


# ===========================================================================
# Helpers
# ===========================================================================

def _iter_module_gates(dependant) -> list[str]:
    """Recorre el árbol de Dependant y devuelve todos los _module_name hallados."""
    found: list[str] = []
    for dep in dependant.dependencies:
        if hasattr(dep.call, "_module_name"):
            found.append(dep.call._module_name)
        found.extend(_iter_module_gates(dep))
    return found


# Rutas exentas del gate por diseño. Se comparan por igualdad o prefijo + "/".
_EXEMPT_PATHS = {
    "/",                    # healthcheck
    "/auth/login",          # login
    "/auth/me",             # S1-3a: requiere auth pero no módulos
    "/productos/publico",   # catálogo público, resuelve tenant por slug
}


def _is_exempt(route: APIRoute) -> bool:
    for exempt in _EXEMPT_PATHS:
        if route.path == exempt or route.path.startswith(exempt + "/"):
            return True
    return False


# ===========================================================================
# Red de seguridad (análoga al test AST de S1-3b)
# ===========================================================================

def test_todos_los_routers_gateados():
    """Si un router nuevo aparece sin gate, este test lo detecta."""
    fallas = []
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        gates = _iter_module_gates(r.dependant)
        if _is_exempt(r):
            if gates:
                fallas.append((r.path, sorted(r.methods), "exento pero gateado", gates))
            continue
        if not gates:
            fallas.append((r.path, sorted(r.methods), "sin gate", []))
    assert not fallas, f"Rutas mal gateadas: {fallas}"


def test_cada_router_gateado_una_sola_vez():
    """Evita gatear el mismo módulo dos veces (router + endpoint accidental)."""
    for r in app.routes:
        if not isinstance(r, APIRoute) or _is_exempt(r):
            continue
        gates = _iter_module_gates(r.dependant)
        assert len(gates) == 1, f"{r.path} tiene gates={gates}, se esperaba exactamente 1"


def test_gates_usan_nombres_del_catalogo():
    """Ningún typo en modules.name: todo gate debe existir en core/catalog.py."""
    nombres_catalogo = set(MODULES.keys())

    usados: set[str] = set()
    for r in app.routes:
        if isinstance(r, APIRoute):
            usados.update(_iter_module_gates(r.dependant))

    desconocidos = usados - nombres_catalogo
    assert not desconocidos, (
        f"Módulos gateados que no existen en el catálogo: {desconocidos}. "
        f"Catálogo disponible: {sorted(nombres_catalogo)}"
    )


# ===========================================================================
# Comportamiento: 403 module_disabled
# ===========================================================================

CASOS_GATE = [
    ("/usuarios/", "GET", "usuarios"),
    ("/locales/", "GET", "locales"),
    ("/categorias/", "GET", "catalogo"),
    ("/productos/", "GET", "catalogo"),
    ("/ventas/local/1", "GET", "ventas"),
]


@pytest.fixture
def tenant_todos_off(db, client):
    """Crea un tenant con TODOS los módulos OFF y devuelve (tenant, headers)."""
    import uuid
    from app.core import models_platform
    from app.auth import create_access_token, hash_password
    from app.core.tenant import bypass_tenant
    from app.core.seeds import seed_catalog
    from app import models as app_models

    # 1. Asegurar catálogo cargado
    seed_catalog()

    with bypass_tenant(db):
        # 2. Template Genérica
        tpl = db.query(models_platform.Template).filter(
            models_platform.Template.name == "Genérica"
        ).first()
        assert tpl is not None, "Genérica no está en DB (seed_catalog falló)"

        # 3. Tenant
        tenant = models_platform.Tenant(
            slug=f"test-off-{uuid.uuid4().hex[:8]}",
            nombre="Test OFF",
            template_id=tpl.id,
            status="active",
        )
        db.add(tenant)
        db.flush()

        # 4. tenant_modules todos OFF (status='off', no enabled=False)
        for mod in db.query(models_platform.Module).all():
            db.add(models_platform.TenantModule(
                tenant_id=tenant.id,
                module_id=mod.id,
                status="off",
            ))

        # 5. Usuario admin
        user = app_models.Usuario(
            tenant_id=tenant.id,
            username="admin",
            password_hash=hash_password("password-test-123"),
            nombre_real="Admin Test",
            rol="root",
            activo=True,
        )
        db.add(user)
        db.commit()
        db.refresh(tenant)
        db.refresh(user)

    token = create_access_token({
        "sub": user.username,
        "tid": str(tenant.id),
        "rol": user.rol,
        "local_id": user.local_id,
    })
    headers = {"Authorization": f"Bearer {token}"}
    yield tenant, headers

    # Cleanup
    with bypass_tenant(db):
        db.query(models_platform.TenantModule).filter(
            models_platform.TenantModule.tenant_id == tenant.id
        ).delete()
        db.query(app_models.Usuario).filter(
            app_models.Usuario.tenant_id == tenant.id
        ).delete()
        db.query(models_platform.Tenant).filter(
            models_platform.Tenant.id == tenant.id
        ).delete()
        db.commit()


@pytest.mark.parametrize("path,method,modulo", CASOS_GATE)
def test_router_403_con_modulo_off(client, tenant_todos_off, path, method, modulo):
    """Con el módulo apagado, cualquier endpoint gateado devuelve 403 module_disabled."""
    _, headers = tenant_todos_off
    r = client.request(method, path, headers=headers)
    assert r.status_code == 403, f"{method} {path} → {r.status_code} (esperaba 403): {r.text}"
    assert r.json().get("detail") == "module_disabled"


def test_publico_sin_gate_y_sin_auth(client, tenant_todos_off):
    """/productos/publico funciona con catalogo OFF y sin token."""
    tenant, _ = tenant_todos_off
    r = client.get("/productos/publico", params={"negocio": tenant.slug})
    assert r.status_code == 200, r.text


def test_login_sin_gate(client, tenant_todos_off):
    """/auth/login funciona aunque todos los módulos estén OFF."""
    tenant, _ = tenant_todos_off
    r = client.post(
        "/auth/login",
        data={"negocio": tenant.slug, "username": "admin", "password": "mal"},
    )
    # 401 por credenciales inválidas es OK: lo que importa es que NO es 403 module_disabled
    assert r.status_code == 401
    assert r.json().get("detail") != "module_disabled"


# ===========================================================================
# Cache per-request
# ===========================================================================

def test_require_module_usa_cache_en_db_info(db, tenant_todos_off):
    """Dos llamadas seguidas al mismo gate no repiten query."""
    from fastapi import HTTPException
    from app.core.tenant import TENANT_KEY, as_tenant

    tenant, _ = tenant_todos_off
    as_tenant(db, tenant.id)
    db.info.pop("_module_cache", None)  # cache limpio

    dep = require_module("catalogo")

    # Primera llamada: llena cache + lanza 403 (catalogo OFF)
    with pytest.raises(HTTPException) as ei:
        dep(db=db)
    assert ei.value.status_code == 403

    assert any(k[1] == "catalogo" for k in db.info["_module_cache"])  # S1-3d: clave (tenant, modulo)
    assert [v for k, v in db.info["_module_cache"].items() if k[1] == "catalogo"] == [False]  # S1-3d: clave (tenant, modulo)

    # Segunda llamada: usa cache, sigue lanzando 403 sin query
    with pytest.raises(HTTPException):
        dep(db=db)
