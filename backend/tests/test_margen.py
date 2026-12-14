"""
test_margen.py — Test de aplicar-margen y precio_historial (S0-2).

Verifica que aplicar_margen registra precio_historial.usuario_id = current_user.id
(no el 1 hardcodeado del código original).

Para que el test distinga "hardcoded 1" de "usuario real", el gerente
debe tener id != 1. Por eso creamos root primero (id=1) y gerente después
(id=2).
"""
import pytest

from app import models
from app.auth import hash_password
from app.core.tenant import LEGACY_TENANT_SLUG


GERENTE_PASSWORD = "test_gerente_password_12345"


@pytest.fixture()
def gerente_con_id_2(db):
    """Crea root (id=1) y gerente (id=2). Devuelve el gerente."""
    root = models.Usuario(
        username="root", password_hash=hash_password("test_root_pwd_1234"),
        rol="root", activo=True,
    )
    gerente = models.Usuario(
        username="gerente.test", password_hash=hash_password(GERENTE_PASSWORD),
        rol="gerente", activo=True,
    )
    db.add_all([root, gerente])
    db.commit()
    db.refresh(root)
    db.refresh(gerente)
    assert root.id == 1, f"root debería tener id=1, tiene {root.id}"
    assert gerente.id == 2, f"gerente debería tener id=2, tiene {gerente.id}"
    return gerente


@pytest.fixture()
def producto_con_costo(db):
    """Crea un producto con precio=1000, precio_costo=800."""
    cat = models.Categoria(nombre="Test Cat", descripcion="para test")
    db.add(cat)
    db.commit()
    db.refresh(cat)

    sub = models.Subcategoria(nombre="Test Sub", categoria_id=cat.id)
    db.add(sub)
    db.commit()
    db.refresh(sub)

    prod = models.Producto(
        nombre="Producto Test S0-4",
        precio=1000,
        precio_costo=800,
        subcategoria_id=sub.id,
        activo=True,
    )
    db.add(prod)
    db.commit()
    db.refresh(prod)
    return prod


@pytest.fixture(autouse=True)
def _seed_modules_legacy(db):
    """S1-5: routers gateados con require_module devuelven 403 sin módulos."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def test_aplicar_margen_registra_usuario_real(client, db, gerente_con_id_2, producto_con_costo):
    # Login como gerente
    r = client.post("/auth/login", data={
        "negocio": LEGACY_TENANT_SLUG,
        "username": "gerente.test",
        "password": GERENTE_PASSWORD,
    })
    assert r.status_code == 200, f"Login gerente falló: {r.text}"
    token = r.json()["access_token"]

    # Aplicar margen
    r = client.post(
        "/productos/aplicar-margen",
        headers={"Authorization": f"Bearer {token}"},
        json={"margen_pct": 10, "scope": "todos"},
    )
    assert r.status_code == 200, f"aplicar-margen falló: {r.status_code} {r.text}"

    # Verificar el historial
    db.expire_all()  # forzar re-query
    historial = db.query(models.PrecioHistorial).filter(
        models.PrecioHistorial.producto_id == producto_con_costo.id,
    ).all()

    assert len(historial) >= 1, "No se registró historial de precio"
    h = historial[-1]
    assert h.usuario_id == gerente_con_id_2.id, (
        f"usuario_id incorrecto: esperado {gerente_con_id_2.id} (gerente.test), "
        f"recibido {h.usuario_id}. Si es 1, el bug del '1' hardcodeado volvió."
    )
    assert h.usuario_id != 1, "usuario_id=1 es el bug original (root hardcodeado)"


# ── S1-3d: validaciones de aplicar-margen ────────────────────────────────────

@pytest.fixture(autouse=True)
def _seed_modulos_s13d(db):
    """Tras el TRUNCATE por test el legacy queda sin tenant_modules: sin este seed
    todo endpoint gateado responde 403 module_disabled (mismo patrón que test_ventas.py)."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _auth_s13d(token):
    return {"Authorization": f"Bearer {token}"}


def test_aplicar_margen_scope_invalido(client, gerente_token):
    r = client.post("/productos/aplicar-margen",
                    json={"margen_pct": 40, "scope": "cualquiera"},
                    headers=_auth_s13d(gerente_token))
    assert r.status_code == 400, r.text


def test_aplicar_margen_categoria_sin_id(client, gerente_token):
    r = client.post("/productos/aplicar-margen",
                    json={"margen_pct": 40, "scope": "categoria"},
                    headers=_auth_s13d(gerente_token))
    assert r.status_code == 400, r.text


def test_aplicar_margen_categoria_inexistente(client, gerente_token):
    r = client.post("/productos/aplicar-margen",
                    json={"margen_pct": 40, "scope": "categoria", "categoria_id": 999999},
                    headers=_auth_s13d(gerente_token))
    assert r.status_code == 404, r.text


def test_aplicar_margen_supera_tope(client, gerente_token):
    r = client.post("/productos/aplicar-margen",
                    json={"margen_pct": 1000.01, "scope": "todos"},
                    headers=_auth_s13d(gerente_token))
    assert r.status_code == 400, r.text


def test_aplicar_margen_999_ok(client, db, gerente_token):
    """999% -> 200: el mayor margen que hoy cabe en margen_individual numeric(5,2)."""
    from decimal import Decimal
    from sqlalchemy import text
    from app.core.tenant import as_tenant, LEGACY_TENANT_ID
    from app.models import Producto

    as_tenant(db, LEGACY_TENANT_ID)
    p = Producto(nombre="Margen 999", precio=Decimal("100.00"), precio_costo=Decimal("10.00"))
    db.add(p)
    db.commit()
    db.refresh(p)
    p_id = p.id

    r = client.post("/productos/aplicar-margen",
                    json={"margen_pct": 999, "scope": "todos"},
                    headers=_auth_s13d(gerente_token))
    assert r.status_code == 200, r.text
    db.expire_all()
    fila = db.execute(text("SELECT precio FROM productos WHERE id = :pid"), {"pid": p_id}).fetchone()
    assert Decimal(fila.precio) == Decimal("109.90")


@pytest.mark.xfail(strict=True, reason=(
    "margen_individual es numeric(5,2) (max 999.99): margen_pct=1000 desborda. "
    "Se arregla ensanchando la columna en S1-3e; entonces este test pasa y hay que quitar el xfail."))
def test_aplicar_margen_tope_1000_exacto(client, db, gerente_token):
    from decimal import Decimal
    from sqlalchemy import text
    from app.core.tenant import as_tenant, LEGACY_TENANT_ID
    from app.models import Producto

    as_tenant(db, LEGACY_TENANT_ID)
    p = Producto(nombre="Margen 1000", precio=Decimal("100.00"), precio_costo=Decimal("10.00"))
    db.add(p)
    db.commit()
    db.refresh(p)
    p_id = p.id

    r = client.post("/productos/aplicar-margen",
                    json={"margen_pct": 1000, "scope": "todos"},
                    headers=_auth_s13d(gerente_token))
    assert r.status_code == 200, r.text
    db.expire_all()
    fila = db.execute(text("SELECT precio FROM productos WHERE id = :pid"), {"pid": p_id}).fetchone()
    assert Decimal(fila.precio) == Decimal("110.00")
