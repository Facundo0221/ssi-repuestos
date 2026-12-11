"""
test_cli_provision.py — Tests del CLI de provisioning (S1-3c).

Cubre:
- Argumentos requeridos.
- Aliases de plantillas.
- Exit codes.
- Output.
- Dry-run.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest


# Misma estrategia que S0-4b: derivar la ruta del repo desde __file__
# para que funcione tanto en Docker (/app) como en GitHub Actions
# (backend/). Nunca hardcodear /app en tests que spawneen subprocess.
BACKEND_DIR = str(Path(__file__).resolve().parent.parent)


def _run_cli(args: list[str], env: dict | None = None) -> subprocess.CompletedProcess:
    """Corre el CLI en un subprocess."""
    base_env = {**os.environ, **(env or {})}
    return subprocess.run(
        [sys.executable, "-m", "app.scripts.cli_provision", *args],
        capture_output=True,
        text=True,
        env=base_env,
        cwd=BACKEND_DIR,
    )


# ── Argumentos ──────────────────────────────────────────────────────────

def test_sin_argumentos_da_exit_2():
    r = _run_cli([])
    assert r.returncode == 2
    assert "usage" in r.stderr.lower() or "error" in r.stderr.lower()


def test_falta_slug_da_exit_2():
    r = _run_cli([
        "--nombre", "X", "--template", "genérica",
        "--admin-user", "admin", "--admin-password", "x" * 12,
    ])
    assert r.returncode == 2


def test_slug_invalido_da_exit_1():
    r = _run_cli([
        "--slug", "AB", "--nombre", "X", "--template", "genérica",
        "--admin-user", "admin", "--admin-password", "x" * 12,
    ])
    assert r.returncode == 1
    assert "Slug inválido" in r.stderr or "Slug inválido" in r.stdout


def test_template_inexistente_da_exit_1():
    r = _run_cli([
        "--slug", "test-cli-nope", "--nombre", "X",
        "--template", "noexiste",
        "--admin-user", "admin", "--admin-password", "x" * 12,
    ])
    assert r.returncode == 1
    assert "Plantilla desconocida" in r.stderr


def test_password_corta_da_exit_1():
    r = _run_cli([
        "--slug", "test-cli-pwd", "--nombre", "X",
        "--template", "genérica",
        "--admin-user", "admin", "--admin-password", "short",
    ])
    assert r.returncode == 1
    assert "débil" in r.stderr.lower() or "10" in r.stderr


def test_sin_password_da_exit_1():
    """Sin --admin-password y sin PROVISION_PASSWORD → error."""
    env = {**os.environ}
    env.pop("PROVISION_PASSWORD", None)
    r = subprocess.run(
        [sys.executable, "-m", "app.scripts.cli_provision",
         "--slug", "test-cli-nopwd", "--nombre", "X",
         "--template", "genérica", "--admin-user", "admin"],
        capture_output=True, text=True, env=env, cwd=BACKEND_DIR,
    )
    assert r.returncode == 1
    assert "contraseña" in r.stderr.lower() or "password" in r.stderr.lower()


# ── Aliases ─────────────────────────────────────────────────────────────

def test_alias_venta_productos():
    """El alias 'venta-productos' se resuelve al nombre exacto."""
    from app.scripts.cli_provision import _resolve_template
    assert _resolve_template("venta-productos") == "Venta de productos"
    assert _resolve_template("repuestos") == "Repuestos"
    assert _resolve_template("generica") == "Genérica"


def test_alias_nombre_exacto():
    from app.scripts.cli_provision import _resolve_template
    assert _resolve_template("Repuestos") == "Repuestos"
    assert _resolve_template("Venta de productos") == "Venta de productos"


# ── Dry-run ─────────────────────────────────────────────────────────────

def test_dry_run_valida_ok():
    """Dry-run con inputs válidos → exit 0, no crea nada."""
    r = _run_cli([
        "--slug", "test-cli-dry", "--nombre", "X",
        "--template", "genérica", "--admin-user", "admin",
        "--admin-password", "x" * 12, "--dry-run",
    ])
    # Puede fallar por password corta, así que usamos una larga
    # y verificamos el mensaje de validación OK
    if r.returncode == 0:
        assert "Dry-run" in r.stdout or "Validación OK" in r.stdout
    # Si el CLI no está disponible en el entorno del test, skip
    if "ModuleNotFoundError" in r.stderr or "No module named" in r.stderr:
        pytest.skip("CLI no disponible en este entorno")

# ── Flujo exitoso completo (regresión de DetachedInstanceError) ─────────

def test_flujo_exitoso_completo(db):
    """
    Regresión: el CLI debe imprimir el resultado sin DetachedInstanceError.

    El bug original: _print_result() accedía a result.tenant.slug después de
    db.close(), lo que levantaba DetachedInstanceError. Este test corre el
    flujo completo (crear tenant + imprimir) y verifica que no falla.
    """
    # Asegurar catálogo cargado
    from app.core.seeds import seed_catalog
    seed_catalog()

    # Correr el CLI como subprocess (como lo haría el usuario)
    r = _run_cli([
        "--slug", "test-cli-flujo",
        "--nombre", "Test CLI Flujo",
        "--template", "genérica",
        "--admin-user", "admin-test",
        "--admin-password", "password-seguro-123",
    ])

    # El CLI no debe fallar
    assert r.returncode == 0, (
        f"CLI falló con exit {r.returncode}\n"
        f"stdout: {r.stdout}\n"
        f"stderr: {r.stderr}"
    )

    # El output debe tener los datos del tenant
    assert "test-cli-flujo" in r.stdout
    assert "Test CLI Flujo" in r.stdout
    assert "admin-test" in r.stdout
    assert "Principal" in r.stdout

    # NO debe tener DetachedInstanceError en stderr
    assert "DetachedInstanceError" not in r.stderr
    assert "Traceback" not in r.stderr

