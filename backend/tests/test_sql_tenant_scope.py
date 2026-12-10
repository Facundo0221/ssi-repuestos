"""
test_sql_tenant_scope.py — Red de seguridad: todo SQL crudo debe filtrar por tenant.

S1-3b agrega `tenant_id` explícito a las 28 sentencias SQL crudo. Este test
recorre los routers con `ast` y falla si una sentencia cruda menciona una
tabla de negocio sin `tenant_id`. Así, un SQL nuevo sin filtro rompe el CI.

Heurísticas:
- Detecta `sql_text(...)` y `text(...)` (incluidas las f-strings).
- Para cada tabla de negocio mencionada, exige `tenant_id` en la misma
  sentencia (o en el SELECT/UPDATE/DELETE correspondiente).
- Excepción documentada: el SQL puede llevar el comentario
  `-- tenant-ok: <motivo>` al principio para saltar el chequeo.
- Detecta `__table__`, `bulk_insert_mappings`, `bulk_update_mappings`,
  `bulk_save_objects`, que esquivan los hooks del ORM.
"""
import ast
import re
from pathlib import Path

import pytest


BACKEND_APP = Path(__file__).resolve().parent.parent / "app"

# Archivos que SÍ pueden tener SQL global (no scopeado por tenant).
EXEMPT_FILES = {
    "app/seed.py",
    "app/seed_demo.py",
    "app/core/tenant.py",       # helpers y hooks
    "app/core/seeds.py",        # carga el catálogo
    "app/core/models_platform.py",  # tablas de plataforma
}

# Tablas de negocio: si una sentencia las menciona, debe tener tenant_id.
BUSINESS_TABLES = [
    "locales", "usuarios", "categorias", "subcategorias", "productos",
    "stock_local", "ajuste_stock", "precio_historial", "ventas", "venta_items",
]

# Marcadores que esquivan el filtro del ORM.
BULK_MARKERS = ("bulk_insert_mappings", "bulk_update_mappings", "bulk_save_objects")
TABLE_ATTR = "__table__"

# Comentario de escape: "-- tenant-ok: <motivo>" dentro del SQL.
TENANT_OK_RE = re.compile(r"--\s*tenant-ok\b", re.IGNORECASE)


def _get_sql_string(node: ast.Call) -> str:
    """
    Devuelve el texto SQL (estático o f-string) de un `sql_text(...)` o
    `text(...)`. F-strings se aplanan a string (las partes dinámicas quedan
    como `{...}`, que no matchean nombres de tablas).
    """
    if not node.args:
        return ""
    arg = node.args[0]
    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
        return arg.value
    if isinstance(arg, ast.JoinedStr):
        # f-string: aplanar
        parts = []
        for v in arg.values:
            if isinstance(v, ast.Constant):
                parts.append(str(v.value))
            else:
                parts.append("{...}")
        return "".join(parts)
    return ""


def _menciona_tabla(sql: str, tabla: str) -> bool:
    """True si el SQL menciona la tabla como palabra completa (case-insensitive)."""
    # `\b` no matchea _ (es word char), así que usamos un regex manual.
    return re.search(rf"(?<![A-Za-z0-9_]){re.escape(tabla)}(?![A-Za-z0-9_])", sql, re.IGNORECASE) is not None


def _check_file(path: Path) -> list[str]:
    """Devuelve lista de errores encontrados en el archivo."""
    src = path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(path))
    rel = path.relative_to(BACKEND_APP.parent)
    rel_str = str(rel).replace("\\", "/")

    if rel_str in EXEMPT_FILES:
        return []

    errors = []
    for node in ast.walk(tree):
        # ── SQL crudo: sql_text(...) o text(...) ──
        if isinstance(node, ast.Call):
            fn = node.func
            fn_name = None
            if isinstance(fn, ast.Name):
                fn_name = fn.id
            elif isinstance(fn, ast.Attribute):
                fn_name = fn.attr

            if fn_name in ("sql_text", "text"):
                sql = _get_sql_string(node)
                if not sql:
                    continue
                if TENANT_OK_RE.search(sql):
                    continue
                for tabla in BUSINESS_TABLES:
                    if _menciona_tabla(sql, tabla):
                        if not re.search(r"\btenant_id\b", sql, re.IGNORECASE):
                            errors.append(
                                f"{path.name}:{node.lineno}: SQL crudo menciona "
                                f"'{tabla}' sin tenant_id. "
                                f"Agregá AND tenant_id = :tid o el comentario "
                                f"-- tenant-ok: <motivo>."
                            )
                        break  # una vez por tabla mencionada

            # ── Bulk ops: esquivan hooks ──
            if fn_name in BULK_MARKERS:
                errors.append(
                    f"{path.name}:{node.lineno}: usa '{fn_name}' (bulk op), que "
                    f"no pasa por los hooks del ORM. Reemplazá por INSERT/UPDATE "
                    f"con el modelo."
                )

        # ── __table__: DML Core ──
        if isinstance(node, ast.Attribute) and node.attr == TABLE_ATTR:
            errors.append(
                f"{path.name}:{getattr(node, 'lineno', '?')}: usa '.__table__' "
                f"(DML Core), que no pasa por los hooks del ORM. Usá el modelo "
                f"con .insert()/.update()/.delete() de SQLAlchemy 2.0."
            )

    return errors


def _walk_backend() -> list[Path]:
    """Recorre app/ excluyendo __pycache__."""
    files = []
    for p in BACKEND_APP.rglob("*.py"):
        if "__pycache__" in str(p):
            continue
        files.append(p)
    return sorted(files)


def test_no_sql_crudo_sin_tenant():
    """Cada sentencia SQL cruda que toca tabla de negocio debe filtrar por tenant."""
    errores: list[str] = []
    for path in _walk_backend():
        errores.extend(_check_file(path))

    if errores:
        pytest.fail(
            "SQL crudo sin tenant_id detectado:\n" + "\n".join(errores)
        )


# ── Tests del propio verificador ─────────────────────────────────────────

def test_checker_detecta_sql_sin_tenant(tmp_path):
    """El checker debe fallar con código de ejemplo malo."""
    p = tmp_path / "bad_example.py"
    p.write_text(
        "from sqlalchemy import text as sql_text\n"
        "def f(db):\n"
        "    return db.execute(sql_text('SELECT id FROM productos'))\n"
    )
    # _check_file espera un path relativo a BACKEND_APP.parent
    # Lo que importa es que parsee y detecte el error.
    src = p.read_text()
    tree = ast.parse(src, filename=str(p))

    errores = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sql_text":
            sql = _get_sql_string(node)
            for tabla in BUSINESS_TABLES:
                if _menciona_tabla(sql, tabla):
                    if not re.search(r"\btenant_id\b", sql, re.IGNORECASE):
                        errores.append((tabla, node.lineno))
                    break

    assert errores, "El checker NO detectó SQL sin tenant — la red está rota"
    assert errores[0][0] == "productos"


def test_checker_acepta_sql_con_tenant(tmp_path):
    """SQL con tenant_id pasa."""
    p = tmp_path / "good_example.py"
    p.write_text(
        "from sqlalchemy import text as sql_text\n"
        "def f(db):\n"
        "    return db.execute(sql_text('SELECT id FROM productos WHERE tenant_id = :tid'), {'tid': 1})\n"
    )
    src = p.read_text()
    tree = ast.parse(src, filename=str(p))

    errores = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sql_text":
            sql = _get_sql_string(node)
            if not re.search(r"\btenant_id\b", sql, re.IGNORECASE):
                errores.append(sql)

    assert not errores, f"No debería fallar: {errores}"


def test_checker_acepta_tenant_ok(tmp_path):
    """El comentario -- tenant-ok salta el chequeo."""
    p = tmp_path / "ok_example.py"
    p.write_text(
        "from sqlalchemy import text as sql_text\n"
        "def f(db):\n"
        "    return db.execute(sql_text('SELECT * FROM productos -- tenant-ok: admin global'))\n"
    )
    src = p.read_text()
    tree = ast.parse(src, filename=str(p))

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sql_text":
            sql = _get_sql_string(node)
            assert TENANT_OK_RE.search(sql), "El regex -- tenant-ok no matchea"
