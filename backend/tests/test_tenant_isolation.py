"""
test_tenant_isolation.py — Aislamiento por tenant en el ORM (S1-3a).

Cubre:
- SELECT filtrado por el tenant de la sesión (incluye agregados y joins).
- Session.get() de un objeto de otro tenant → None (también con identity map).
- UPDATE y DELETE masivos: no tocan filas de otro tenant (with_loader_criteria
  en SQLAlchemy 2.0 filtra DML habilitado por ORM; acá queda testeado).
- Cargas perezosas de relaciones.
- Falla cerrada sin tenant; bypass explícito; as_tenant como `with`.
- before_flush: asigna el tenant de la sesión y rechaza uno distinto,
  verificando que NO lo hace el server_default puente (doble red).
- Aislamiento extremo a extremo por HTTP con dos tenants.

Límite conocido (S1-3b): SQL crudo (`sql_text`) no pasa por estos hooks.
"""
import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app import models
from app.core import models_platform
from app.core.tenant import (
    LEGACY_TENANT_ID, TenantContextError, TenantMismatchError,
    as_tenant, bypass_tenant, get_tenant_id,
)

A = LEGACY_TENANT_ID  # la sesión del test arranca en el tenant legacy


def _productos(db, tenant_id, nombres):
    """Crea productos dentro de `tenant_id` (como lo haría un request)."""
    with bypass_tenant(db):
        pass
    as_tenant(db, tenant_id)
    objs = [models.Producto(nombre=n, precio=10) for n in nombres]
    db.add_all(objs)
    db.commit()
    return [o.id for o in objs]


@pytest.fixture()
def datos(db, tenant_b):
    """2 productos en A y 2 en B. Devuelve ids; la sesión queda en A."""
    ids_a = _productos(db, A, ["A1", "A2"])
    ids_b = _productos(db, tenant_b.id, ["B1", "B2"])
    as_tenant(db, A)
    return {"A": ids_a, "B": ids_b, "b": tenant_b}


def _nombres(db):
    return sorted(p.nombre for p in db.query(models.Producto).all())


# ── SELECT ───────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _seed_modules_legacy(db):
    """S1-5: routers gateados con require_module devuelven 403 sin módulos."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def test_select_solo_ve_el_tenant_de_la_sesion(db, datos):
    # Se alterna A, B, A para descartar que el filtro quede cacheado.
    assert _nombres(db) == ["A1", "A2"]
    as_tenant(db, datos["b"].id)
    assert _nombres(db) == ["B1", "B2"]
    as_tenant(db, A)
    assert _nombres(db) == ["A1", "A2"]


def test_agregados_filtrados(db, datos):
    assert db.query(func.count(models.Producto.id)).scalar() == 2
    assert db.execute(select(func.count()).select_from(models.Producto)).scalar() == 2


def test_join_filtrado_en_ambas_tablas(db, datos):
    cat = models.Categoria(nombre="Cat A")
    db.add(cat)
    db.flush()
    db.add(models.Subcategoria(nombre="Sub A", categoria_id=cat.id))
    db.commit()

    as_tenant(db, datos["b"].id)
    rows = db.query(models.Subcategoria).join(models.Categoria).all()
    assert rows == [], "un join desde B no debe ver categorías/subcategorías de A"


def test_filtro_explicito_por_otro_tenant_no_devuelve_nada(db, datos):
    """Aunque el código pida tenant_id=B estando en A, no sale nada."""
    n = db.query(models.Producto).filter(
        models.Producto.tenant_id == datos["b"].id
    ).count()
    assert n == 0


# ── Session.get ──────────────────────────────────────────────────────────

def test_get_de_otro_tenant_devuelve_none(db, datos):
    assert db.get(models.Producto, datos["B"][0]) is None
    assert db.get(models.Producto, datos["A"][0]) is not None


def test_get_no_devuelve_desde_el_identity_map_tras_cambiar_de_tenant(db, datos):
    """Un objeto cargado bajo B no debe poder leerse con get() ya estando en A."""
    as_tenant(db, datos["b"].id)
    assert db.get(models.Producto, datos["B"][0]) is not None  # queda en el identity map
    as_tenant(db, A)
    assert db.get(models.Producto, datos["B"][0]) is None


# ── UPDATE / DELETE masivos ──────────────────────────────────────────────

def test_mass_update_no_toca_filas_de_otro_tenant(db, datos):
    r = db.execute(update(models.Producto).values(nombre="TOCADO"))
    db.commit()
    assert r.rowcount == 2, "solo las 2 filas de A"
    with bypass_tenant(db):
        por_tenant = {
            t: sorted(p.nombre for p in db.query(models.Producto).filter(
                models.Producto.tenant_id == t))
            for t in (A, datos["b"].id)
        }
    assert por_tenant[A] == ["TOCADO", "TOCADO"]
    assert por_tenant[datos["b"].id] == ["B1", "B2"], "B no se tocó"


def test_mass_update_filter_by_tenant_otro_no_toca_nada(db, datos):
    n = db.query(models.Producto).filter_by(tenant_id=datos["b"].id).update(
        {"nombre": "HACK"}, synchronize_session=False
    )
    db.commit()
    assert n == 0
    with bypass_tenant(db):
        assert sorted(p.nombre for p in db.query(models.Producto).filter_by(
            tenant_id=datos["b"].id)) == ["B1", "B2"]


def test_mass_delete_no_toca_filas_de_otro_tenant(db, datos):
    r = db.execute(delete(models.Producto))
    db.commit()
    assert r.rowcount == 2
    with bypass_tenant(db):
        assert sorted(p.nombre for p in db.query(models.Producto)) == ["B1", "B2"]


def test_mass_delete_filter_by_tenant_otro_no_toca_nada(db, datos):
    n = db.query(models.Producto).filter_by(tenant_id=datos["b"].id).delete(
        synchronize_session=False
    )
    db.commit()
    assert n == 0
    with bypass_tenant(db):
        assert db.query(models.Producto).count() == 4


# ── Relaciones (carga perezosa) ──────────────────────────────────────────

def test_lazy_load_no_trae_hijos_de_otro_tenant(db, tenant_b):
    """
    Una subcategoría de B apuntando (por FK) a una categoría de A no debe
    aparecer en `categoria.subcategorias` cuando se lee desde A.
    """
    cat = models.Categoria(nombre="Cat A")
    db.add(cat)
    db.add(models.Subcategoria(nombre="Sub de A", categoria=cat))
    db.commit()
    cat_id = cat.id

    with bypass_tenant(db):          # permite insertar con tenant_id distinto
        db.add(models.Subcategoria(nombre="Sub de B", categoria_id=cat_id,
                                   tenant_id=tenant_b.id))
        db.commit()

    cat = db.get(models.Categoria, cat_id)
    assert [s.nombre for s in cat.subcategorias] == ["Sub de A"]


def test_cambiar_de_tenant_no_pierde_lo_pendiente(db, tenant_b):
    """Lo agregado bajo A se guarda en A aunque se cambie a B antes del commit."""
    db.add(models.Producto(nombre="Pendiente de A", precio=1))
    as_tenant(db, tenant_b.id)          # hace flush() del pendiente bajo A
    db.commit()
    with bypass_tenant(db):
        p = db.query(models.Producto).filter_by(nombre="Pendiente de A").one()
        assert p.tenant_id == A


# ── Falla cerrada, bypass, as_tenant ─────────────────────────────────────

def test_falla_cerrada_sin_tenant(db_engine, migrated_db):
    s = sessionmaker(bind=db_engine)()
    try:
        with pytest.raises(TenantContextError):
            s.query(models.Producto).all()
        with pytest.raises(TenantContextError):
            s.execute(select(models.Usuario))
        # Tablas de plataforma: no exigen tenant (el login las usa para resolverlo).
        s.query(models_platform.Tenant).all()
    finally:
        s.close()


def test_bypass_ve_todos_los_tenants(db, datos):
    with bypass_tenant(db):
        assert db.query(models.Producto).count() == 4
    assert get_tenant_id(db) == A, "bypass como `with` restaura el tenant"
    assert db.query(models.Producto).count() == 2


def test_as_tenant_como_with_restaura(db, datos):
    with as_tenant(db, datos["b"].id):
        assert _nombres(db) == ["B1", "B2"]
    assert get_tenant_id(db) == A
    assert _nombres(db) == ["A1", "A2"]


def test_as_tenant_acepta_string_uuid(db, datos):
    as_tenant(db, str(datos["b"].id))
    assert _nombres(db) == ["B1", "B2"]


def test_as_tenant_none_es_error(db):
    with pytest.raises(ValueError):
        as_tenant(db, None)


# ── before_flush (doble red con el server_default puente) ────────────────

def test_before_flush_asigna_el_tenant_de_la_sesion(db, tenant_b):
    """Con tenant B en la sesión, el producto nace en B, NO en el legacy."""
    as_tenant(db, tenant_b.id)
    p = models.Producto(nombre="Nace en B", precio=1)
    db.add(p)
    db.flush()
    assert p.tenant_id == tenant_b.id
    assert p.tenant_id != LEGACY_TENANT_ID
    pid = p.id
    db.commit()
    with bypass_tenant(db):
        tid = db.execute(text("SELECT tenant_id FROM productos WHERE id = :i"),
                         {"i": pid}).scalar()
    assert tid == tenant_b.id


def test_before_flush_funciona_sin_el_server_default(db, tenant_b):
    """
    Prueba que before_flush SE EJECUTÓ y no que el server_default lo tapó:
    se quita el default dentro de la transacción (DDL transaccional de
    Postgres), se verifica que sin tenant el INSERT falla, y que con
    as_tenant(B) el INSERT funciona. Al final rollback: el default vuelve.
    """
    db.execute(text("ALTER TABLE productos ALTER COLUMN tenant_id DROP DEFAULT"))
    try:
        with bypass_tenant(db):
            with pytest.raises(IntegrityError):
                with db.begin_nested():
                    db.add(models.Producto(nombre="Sin tenant", precio=1))
                    db.flush()

        as_tenant(db, tenant_b.id)
        p = models.Producto(nombre="Con tenant B", precio=1)
        db.add(p)
        db.flush()
        assert p.tenant_id == tenant_b.id
    finally:
        db.rollback()   # restaura el DEFAULT


def test_before_flush_rechaza_objeto_de_otro_tenant(db, tenant_b):
    db.add(models.Producto(nombre="Ajeno", precio=1, tenant_id=tenant_b.id))
    with pytest.raises(TenantMismatchError):
        db.flush()
    db.rollback()


# ── Extremo a extremo por HTTP ───────────────────────────────────────────

PASS_A = "password_gerente_a_123"
PASS_B = "password_gerente_b_123"


def _login(client, negocio, username, password):
    r = client.post("/auth/login", data={
        "negocio": negocio, "username": username, "password": password,
    })
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def dos_negocios(db, client, tenant_b, make_usuario):
    make_usuario(A, "gerente", PASS_A)
    make_usuario(tenant_b.id, "gerente", PASS_B)   # mismo username, otro tenant
    ids_a = _productos(db, A, ["Prod A1", "Prod A2"])
    ids_b = _productos(db, tenant_b.id, ["Prod B1"])
    return {
        "hA": _login(client, "motorepuesto", "gerente", PASS_A),
        "hB": _login(client, "negocio-b", "gerente", PASS_B),
        "ids_a": ids_a, "ids_b": ids_b,
    }


def test_http_listado_solo_del_propio_tenant(client, dos_negocios):
    r = client.get("/productos/", headers=dos_negocios["hA"])
    assert r.status_code == 200
    assert sorted(p["nombre"] for p in r.json()) == ["Prod A1", "Prod A2"]

    r = client.get("/productos/", headers=dos_negocios["hB"])
    assert [p["nombre"] for p in r.json()] == ["Prod B1"]


def test_http_obtener_producto_de_otro_tenant_da_404(client, dos_negocios):
    r = client.get(f"/productos/{dos_negocios['ids_b'][0]}", headers=dos_negocios["hA"])
    assert r.status_code == 404


def test_http_modificar_y_borrar_producto_de_otro_tenant_da_404(client, dos_negocios):
    pid = dos_negocios["ids_b"][0]
    r = client.patch(f"/productos/{pid}", headers=dos_negocios["hA"], json={"nombre": "HACK"})
    assert r.status_code == 404
    r = client.delete(f"/productos/{pid}", headers=dos_negocios["hA"])
    assert r.status_code == 404
    # sigue intacto para su dueño
    r = client.get(f"/productos/{pid}", headers=dos_negocios["hB"])
    assert r.status_code == 200 and r.json()["nombre"] == "Prod B1"


def test_http_crear_producto_nace_en_el_tenant_del_token(client, db, dos_negocios, tenant_b):
    r = client.post("/productos/", headers=dos_negocios["hB"],
                    json={"nombre": "Nuevo B", "precio": 5})
    assert r.status_code == 201, r.text
    with bypass_tenant(db):
        p = db.get(models.Producto, r.json()["id"])
        assert p.tenant_id == tenant_b.id


def test_http_usuarios_de_otro_tenant_no_se_ven(client, db, tenant_b, make_usuario):
    make_usuario(A, "root", "root_password_a_12345", rol="root")
    make_usuario(tenant_b.id, "root", "root_password_b_12345", rol="root")
    make_usuario(tenant_b.id, "solo_en_b", "password_b_12345")
    h = _login(client, "motorepuesto", "root", "root_password_a_12345")
    r = client.get("/usuarios/", headers=h)
    assert r.status_code == 200
    assert "solo_en_b" not in [u["username"] for u in r.json()]
