"""S1-6a: rol app_user + grants (preparacion de RLS)."""
import os

import psycopg2
import psycopg2.errors
import pytest
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError


def _nombres(db, sql):
    return [r[0] for r in db.execute(text(sql))]


def _tablas_negocio(db):
    return _nombres(db, "SELECT tablename FROM pg_tables "
                        "WHERE schemaname = 'public' AND tablename NOT IN ('alembic_version', 'platform_users') ORDER BY 1")


def test_app_user_atributos(db):
    row = db.execute(text(
        "SELECT rolsuper, rolinherit, rolcreatedb, rolcreaterole, rolcanlogin, "
        "rolbypassrls, rolreplication FROM pg_roles WHERE rolname = 'app_user'"
    )).first()
    assert row is not None, "app_user no existe"
    assert row.rolcanlogin is True
    assert row.rolsuper is False
    assert row.rolinherit is False
    assert row.rolcreatedb is False
    assert row.rolcreaterole is False
    assert row.rolreplication is False
    assert row.rolbypassrls is False, "app_user no debe saltarse RLS"


def test_app_user_dml_en_todas_las_tablas_sin_extras(db):
    tablas = _tablas_negocio(db)
    assert len(tablas) >= 10
    for t in tablas:
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
            ok = db.execute(text("SELECT has_table_privilege('app_user', :t, :p)"),
                            {"t": f"public.{t}", "p": priv}).scalar()
            assert ok is True, f"app_user sin {priv} en {t}"
        for priv in ("TRUNCATE", "REFERENCES", "TRIGGER"):
            ok = db.execute(text("SELECT has_table_privilege('app_user', :t, :p)"),
                            {"t": f"public.{t}", "p": priv}).scalar()
            assert ok is False, f"app_user no deberia tener {priv} en {t}"


def test_app_user_usa_todas_las_secuencias(db):
    secuencias = _nombres(db, "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                              "WHERE n.nspname = 'public' AND c.relkind = 'S' ORDER BY 1")
    assert secuencias, "no hay secuencias en public"
    for s in secuencias:
        for priv in ("USAGE", "SELECT"):
            ok = db.execute(text("SELECT has_sequence_privilege('app_user', :s, :p)"),
                            {"s": f"public.{s}", "p": priv}).scalar()
            assert ok is True, f"app_user sin {priv} en la secuencia {s}"


def test_app_user_no_toca_alembic_version(db):
    for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
        ok = db.execute(text("SELECT has_table_privilege('app_user', 'public.alembic_version', :p)"),
                        {"p": priv}).scalar()
        assert ok is False, f"app_user no deberia tener {priv} en alembic_version"


def test_app_user_schema_usage_sin_create(db):
    assert db.execute(text("SELECT has_schema_privilege('app_user', 'public', 'USAGE')")).scalar() is True
    assert db.execute(text("SELECT has_schema_privilege('app_user', 'public', 'CREATE')")).scalar() is False


def test_app_user_lee_pero_no_puede_crear_tablas(db):
    db.execute(text("SET LOCAL ROLE app_user"))
    try:
        assert db.execute(text("SELECT COUNT(*) FROM tenants")).scalar() >= 0
        with pytest.raises(ProgrammingError):
            db.execute(text("CREATE TABLE zz_s16a_no_debe_existir (id integer)"))
    finally:
        db.rollback()  # revierte SET LOCAL y la transaccion abortada


def test_app_user_login_real_con_password(migrated_db):
    url = make_url(os.environ["DATABASE_URL"])
    conn = psycopg2.connect(host=url.host, port=url.port or 5432, dbname=url.database,
                            user="app_user", password=os.environ["APP_DB_PASSWORD"])
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT current_user")
            assert cur.fetchone()[0] == "app_user"
            cur.execute("SELECT COUNT(*) FROM tenants")
            assert cur.fetchone()[0] >= 0
        conn.rollback()
        with conn.cursor() as cur:
            with pytest.raises(psycopg2.errors.InsufficientPrivilege):
                cur.execute("SELECT * FROM alembic_version")
    finally:
        conn.close()
