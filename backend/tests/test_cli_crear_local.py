"""test_cli_crear_local.py — CLI que agrega un local a un tenant existente (B7 Locales)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

from app import models
from app.core import models_platform
from app.core.tenant import LEGACY_TENANT_ID, as_tenant, bypass_tenant
from app.scripts.cli_crear_local import (
    CupoAlcanzadoError,
    NombreInvalidoError,
    TenantNoEncontradoError,
    crear_local,
)

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)
SLUG = "negocio-b"


@pytest.fixture(autouse=True)
def _seed(db):
    from app.core.seeds import seed_catalog, seed_legacy_tenant, seed_plans
    seed_catalog()
    seed_legacy_tenant()
    seed_plans()
    return db


def _poner_plan(db, tenant_id, code):
    with bypass_tenant(db):
        plan = db.query(models_platform.Plan).filter_by(code=code).one()
        db.get(models_platform.Tenant, tenant_id).plan_id = plan.id
        db.commit()


def _activos(db, tenant_id):
    with as_tenant(db, tenant_id):
        return (
            db.query(models.Local)
            .filter(models.Local.tenant_id == tenant_id, models.Local.activo.is_(True))
            .count()
        )


def _dejar_activos(db, tenant_id, n):
    """Lleva el tenant a exactamente n locales activos (sin plan, asi que no hay cupo que respetar)."""
    actuales = _activos(db, tenant_id)
    assert actuales <= n, f"el tenant de prueba ya tiene {actuales} locales activos"
    for i in range(actuales, n):
        crear_local(db, slug=SLUG, nombre=f"Local {i + 1}")
    assert _activos(db, tenant_id) == n


def test_sin_plan_crea_sin_control(db, tenant_b):
    tid = tenant_b.id
    antes = _activos(db, tid)
    r = crear_local(db, slug=SLUG, nombre="Sucursal Norte", direccion="Av. 1")
    assert r.local_id is not None
    assert r.limite is None and r.plan_code is None and r.excedio_cupo is False
    assert _activos(db, tid) == antes + 1


def test_plan_free_con_cupo_lleno_aborta(db, tenant_b):
    tid = tenant_b.id
    _dejar_activos(db, tid, 1)
    _poner_plan(db, tid, "free")  # free: 1 local
    with pytest.raises(CupoAlcanzadoError, match="1 de 1"):
        crear_local(db, slug=SLUG, nombre="Otro")
    assert _activos(db, tid) == 1


def test_force_crea_igual_y_avisa(db, tenant_b):
    tid = tenant_b.id
    _dejar_activos(db, tid, 1)
    _poner_plan(db, tid, "free")
    r = crear_local(db, slug=SLUG, nombre="Otro", force=True)
    assert r.excedio_cupo is True
    assert r.local_id is not None
    assert _activos(db, tid) == 2


def test_plan_pro_con_cupo_libre(db, tenant_b):
    tid = tenant_b.id
    _poner_plan(db, tid, "pro")  # pro: 5 locales
    antes = _activos(db, tid)
    r = crear_local(db, slug=SLUG, nombre="Nuevo")
    assert r.limite == 5 and r.plan_code == "pro" and r.excedio_cupo is False
    assert _activos(db, tid) == antes + 1


def test_plan_business_sin_tope(db, tenant_b):
    tid = tenant_b.id
    _poner_plan(db, tid, "business")  # business: limits = None
    r = crear_local(db, slug=SLUG, nombre="Nuevo")
    assert r.limite is None and r.plan_code == "business" and r.excedio_cupo is False


def test_local_inactivo_no_ocupa_cupo(db, tenant_b):
    tid = tenant_b.id
    _dejar_activos(db, tid, 1)
    _poner_plan(db, tid, "free")
    with as_tenant(db, tid):
        for local in db.query(models.Local).filter(models.Local.tenant_id == tid):
            local.activo = False
        db.commit()
    assert _activos(db, tid) == 0
    crear_local(db, slug=SLUG, nombre="Reemplazo")  # no aborta: no hay activos
    assert _activos(db, tid) == 1


def test_dry_run_no_crea(db, tenant_b):
    tid = tenant_b.id
    antes = _activos(db, tid)
    r = crear_local(db, slug=SLUG, nombre="Solo prueba", dry_run=True)
    assert r.dry_run is True and r.local_id is None
    assert _activos(db, tid) == antes


def test_dry_run_respeta_el_cupo(db, tenant_b):
    tid = tenant_b.id
    _dejar_activos(db, tid, 1)
    _poner_plan(db, tid, "free")
    with pytest.raises(CupoAlcanzadoError):
        crear_local(db, slug=SLUG, nombre="Otro", dry_run=True)
    assert _activos(db, tid) == 1


def test_tenant_inexistente(db):
    with pytest.raises(TenantNoEncontradoError):
        crear_local(db, slug="no-existe", nombre="X")


@pytest.mark.parametrize("nombre", ["", "   ", "x" * 101])
def test_nombre_invalido(db, tenant_b, nombre):
    with pytest.raises(NombreInvalidoError):
        crear_local(db, slug=SLUG, nombre=nombre)


def test_no_toca_a_otro_tenant(db, tenant_b):
    legacy_antes = _activos(db, LEGACY_TENANT_ID)
    crear_local(db, slug=SLUG, nombre="Solo de B")
    assert _activos(db, LEGACY_TENANT_ID) == legacy_antes


def _run_cli(args):
    return subprocess.run(
        [sys.executable, "-m", "app.scripts.cli_crear_local", *args],
        capture_output=True, text=True, env={**os.environ}, cwd=BACKEND_DIR,
    )


def test_cli_sin_argumentos_da_exit_2():
    assert _run_cli([]).returncode == 2


def test_cli_falta_nombre_da_exit_2():
    assert _run_cli(["--slug", SLUG]).returncode == 2
