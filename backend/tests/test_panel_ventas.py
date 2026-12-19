"""B2a: GET /ventas/panel, huso horario en /ventas/estadisticas/generales y nombre_real en /tenant/config.

"Ahora" se fija con monkeypatch sobre app.routers.ventas._ahora_ba (sin tocar datetime).
Los dias se calculan en hora de Buenos Aires (UTC-3, sin horario de verano).
"""
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app import models
from app.core.tenant import LEGACY_TENANT_ID

TZ = ZoneInfo("America/Argentina/Buenos_Aires")
PWD_VENDEDOR = "test_vendedor_password_12345"


@pytest.fixture(autouse=True)
def _seed_modulos(db):
    """Sin tenant_modules del legacy (TRUNCATE por test) el modulo `ventas` daria 403."""
    from app.core.seeds import seed_catalog, seed_legacy_tenant
    seed_catalog()
    seed_legacy_tenant()
    return db


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def ba(dia, hora, minuto=0):
    """Instante de diciembre de 2026 en hora de Buenos Aires."""
    return datetime(2026, 12, dia, hora, minuto, tzinfo=TZ)


def _fijar_ahora(monkeypatch, ahora):
    monkeypatch.setattr("app.routers.ventas._ahora_ba", lambda: ahora)


def _crear_local(db, nombre):
    local = models.Local(nombre=nombre)
    db.add(local)
    db.commit()
    return local.id


def _crear_venta(db, local_id, usuario_id, total, cuando, anulada=False):
    v = models.Venta(
        local_id=local_id, usuario_id=usuario_id, total=Decimal(total),
        creado_en=cuando, anulada=anulada,
    )
    db.add(v)
    db.commit()
    return v.id


def test_panel_serie_7_dias_con_ceros_y_sin_anuladas(client, db, gerente_token, gerente_user, monkeypatch):
    _fijar_ahora(monkeypatch, ba(19, 15))
    local = _crear_local(db, "Casa Central")
    uid = gerente_user.id
    _crear_venta(db, local, uid, "100.00", ba(19, 10))
    _crear_venta(db, local, uid, "50.00", ba(19, 11))
    _crear_venta(db, local, uid, "999.00", ba(19, 12), anulada=True)  # no cuenta en hoy ni en la serie
    _crear_venta(db, local, uid, "30.00", ba(17, 9))
    _crear_venta(db, local, uid, "777.00", ba(12, 9))  # fuera de la ventana de 7 dias

    r = client.get("/ventas/panel", headers=_auth(gerente_token))
    assert r.status_code == 200, r.text
    d = r.json()

    assert [x["fecha"] for x in d["serie_7_dias"]] == [f"2026-12-{n}" for n in range(13, 20)]
    assert [Decimal(x["total"]) for x in d["serie_7_dias"]] == [0, 0, 0, 0, 30, 0, 150]
    assert [x["tickets"] for x in d["serie_7_dias"]] == [0, 0, 0, 0, 1, 0, 2]
    assert Decimal(d["hoy"]["total"]) == Decimal("150.00")
    assert d["hoy"]["tickets"] == 2
    assert Decimal(d["hoy"]["promedio"]) == Decimal("75.00")

    # recientes SI incluye anuladas (el frontend las tacha): 4 en la ventana mas la de hace 7 dias.
    assert len(d["recientes"]) == 5
    assert d["recientes"][0]["anulada"] is True


def test_panel_sin_ventas_hoy_promedio_cero(client, gerente_token, monkeypatch):
    _fijar_ahora(monkeypatch, ba(19, 15))
    d = client.get("/ventas/panel", headers=_auth(gerente_token)).json()
    assert d["hoy"]["tickets"] == 0
    assert Decimal(d["hoy"]["total"]) == 0
    assert Decimal(d["hoy"]["promedio"]) == 0
    assert len(d["serie_7_dias"]) == 7
    assert d["recientes"] == []


def test_panel_borde_horario_noche(client, db, gerente_token, gerente_user, monkeypatch):
    """22:30 en Buenos Aires ya es el dia siguiente en UTC: 'hoy' tiene que seguir siendo el 19."""
    _fijar_ahora(monkeypatch, ba(19, 22, 30))
    local = _crear_local(db, "Casa Central")
    uid = gerente_user.id
    _crear_venta(db, local, uid, "100.00", ba(19, 22, 10))  # 01:10 UTC del 20
    _crear_venta(db, local, uid, "40.00", ba(18, 23, 30))   # 02:30 UTC del 19, pero es del 18 en BA

    d = client.get("/ventas/panel", headers=_auth(gerente_token)).json()
    assert d["serie_7_dias"][-1]["fecha"] == "2026-12-19"
    assert d["hoy"]["tickets"] == 1
    assert Decimal(d["hoy"]["total"]) == Decimal("100.00")
    assert d["serie_7_dias"][-2]["fecha"] == "2026-12-18"
    assert Decimal(d["serie_7_dias"][-2]["total"]) == Decimal("40.00")


def test_generales_hoy_usa_hora_de_buenos_aires(client, db, gerente_token, gerente_user, monkeypatch):
    """Regresion: antes comparaba contra date.today() (UTC del servidor)."""
    _fijar_ahora(monkeypatch, ba(19, 22, 30))
    local = _crear_local(db, "Casa Central")
    _crear_venta(db, local, gerente_user.id, "100.00", ba(19, 22, 10))

    r = client.get("/ventas/estadisticas/generales", headers=_auth(gerente_token))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["total_ventas_hoy"] == 1
    assert Decimal(d["monto_ventas_hoy"]) == Decimal("100.00")


def test_panel_filtra_por_local(client, db, gerente_token, gerente_user, monkeypatch):
    _fijar_ahora(monkeypatch, ba(19, 15))
    norte = _crear_local(db, "Norte")
    sur = _crear_local(db, "Sur")
    uid = gerente_user.id
    _crear_venta(db, norte, uid, "100.00", ba(19, 10))
    _crear_venta(db, sur, uid, "40.00", ba(19, 11))

    todos = client.get("/ventas/panel", headers=_auth(gerente_token)).json()
    assert Decimal(todos["hoy"]["total"]) == Decimal("140.00")
    assert todos["hoy"]["tickets"] == 2
    assert len(todos["recientes"]) == 2

    solo = client.get(f"/ventas/panel?local_id={norte}", headers=_auth(gerente_token)).json()
    assert Decimal(solo["hoy"]["total"]) == Decimal("100.00")
    assert solo["hoy"]["tickets"] == 1
    assert [x["local_id"] for x in solo["recientes"]] == [norte]
    assert solo["recientes"][0]["local_nombre"] == "Norte"


def test_panel_recientes_maximo_10_con_nombres_y_orden(client, db, gerente_token, gerente_user, monkeypatch):
    _fijar_ahora(monkeypatch, ba(19, 15))
    local = _crear_local(db, "Casa Central")
    uid = gerente_user.id
    for i in range(12):
        _crear_venta(db, local, None if i == 11 else uid, "10.00", ba(19, 8, i))

    rec = client.get("/ventas/panel", headers=_auth(gerente_token)).json()["recientes"]
    assert len(rec) == 10
    ids = [x["id"] for x in rec]
    assert ids == sorted(ids, reverse=True)

    assert rec[0]["hora"] == "08:11" and rec[0]["fecha"] == "2026-12-19"
    assert rec[0]["vendedor_id"] is None and rec[0]["vendedor_nombre"] is None  # venta sin vendedor
    assert rec[1]["vendedor_id"] == uid and rec[1]["vendedor_nombre"] == "Gerente Test"
    assert rec[1]["local_nombre"] == "Casa Central"
    assert rec[1]["anulada"] is False


def test_panel_local_inexistente_404(client, gerente_token):
    r = client.get("/ventas/panel?local_id=99999", headers=_auth(gerente_token))
    assert r.status_code == 404


def test_panel_sin_auth_401(client):
    assert client.get("/ventas/panel").status_code == 401


def test_panel_vendedor_403(client, make_usuario):
    make_usuario(LEGACY_TENANT_ID, "vendedor.test", PWD_VENDEDOR, rol="vendedor")
    r = client.post("/auth/login", data={
        "negocio": "motorepuesto", "username": "vendedor.test", "password": PWD_VENDEDOR,
    })
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    assert client.get("/ventas/panel", headers=_auth(token)).status_code == 403


def test_panel_no_mezcla_tenants(client, dos_mundos, gerente_token):
    r = client.get("/ventas/panel", headers=_auth(gerente_token))
    assert r.status_code == 200, r.text
    assert [x["id"] for x in r.json()["recientes"]] == [dos_mundos["ids_a"]["venta"]]

    # Un local de otro tenant no existe para este usuario.
    r2 = client.get(f"/ventas/panel?local_id={dos_mundos['ids_b']['local']}", headers=_auth(gerente_token))
    assert r2.status_code == 404


def test_config_incluye_nombre_real(client, gerente_token):
    r = client.get("/tenant/config", headers=_auth(gerente_token))
    assert r.status_code == 200, r.text
    assert r.json()["usuario"]["nombre_real"] == "Gerente Test"
