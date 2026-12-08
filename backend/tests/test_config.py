"""
test_config.py — Tests de configuración y seguridad (S0-1b).

Verifica que el arranque falla con mensajes claros si faltan
o son inseguras las variables críticas:
- ROOT_PASSWORD (seed_root_user)
- SECRET_KEY (app.auth al importar)
- DATABASE_URL (app.database al importar)

Los dos últimos corren en subprocess porque el RuntimeError salta
al importar el módulo. Un monkeypatch + reload no es confiable
(Python cachea el módulo en sys.modules).
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest


# ── Helpers ──────────────────────────────────────────────────────────────

BACKEND_DIR = str(Path(__file__).resolve().parent.parent)


def _run_python(module: str, env_overrides: dict, cwd: str = BACKEND_DIR) -> subprocess.CompletedProcess:
    """Corre `python -c "import <module>"` en un subprocess con env custom."""
    env = {**os.environ, **env_overrides}
    # Garantizar un DATABASE_URL válido para que el único guard
    # que falle sea el que estamos testeando.
    if module == "app.auth":
        env.setdefault("DATABASE_URL", "postgresql://noop:noop@db:5432/motorespuesto_test")
    if module == "app.database":
        env.setdefault("SECRET_KEY", "x" * 40)  # válido, para no enmascarar
    return subprocess.run(
        [sys.executable, "-c", f"import {module}"],
        env=env,
        capture_output=True,
        text=True,
        cwd=cwd,
    )


# ── ROOT_PASSWORD (via seed_root_user, inline) ───────────────────────────

def test_root_password_missing(monkeypatch):
    monkeypatch.delenv("ROOT_PASSWORD", raising=False)
    from app.seed import seed_root_user
    with pytest.raises(RuntimeError, match="ROOT_PASSWORD"):
        seed_root_user()


def test_root_password_too_short(monkeypatch):
    monkeypatch.setenv("ROOT_PASSWORD", "abc")
    from app.seed import seed_root_user
    with pytest.raises(RuntimeError, match="ROOT_PASSWORD"):
        seed_root_user()


def test_root_password_placeholder(monkeypatch):
    monkeypatch.setenv("ROOT_PASSWORD", "cambia_esto_por_una_clave_larga_y_unica")
    from app.seed import seed_root_user
    with pytest.raises(RuntimeError, match="ROOT_PASSWORD"):
        seed_root_user()


def test_root_password_root1234(monkeypatch):
    monkeypatch.setenv("ROOT_PASSWORD", "root1234")
    from app.seed import seed_root_user
    with pytest.raises(RuntimeError, match="ROOT_PASSWORD"):
        seed_root_user()


# ── SECRET_KEY (via import app.auth, subprocess) ─────────────────────────

def test_secret_key_missing():
    r = _run_python("app.auth", {"SECRET_KEY": ""})
    assert r.returncode != 0, "import app.auth sin SECRET_KEY debería fallar"
    assert "SECRET_KEY" in r.stderr, f"stderr: {r.stderr}"
    assert "RuntimeError" in r.stderr, f"stderr: {r.stderr}"


def test_secret_key_too_short():
    r = _run_python("app.auth", {"SECRET_KEY": "abc"})
    assert r.returncode != 0, "SECRET_KEY de 3 chars debería fallar"
    assert "SECRET_KEY" in r.stderr
    assert "RuntimeError" in r.stderr


def test_secret_key_placeholder():
    r = _run_python("app.auth", {"SECRET_KEY": "cambia_esto_por_una_clave_generada_con_secrets_token_urlsafe"})
    assert r.returncode != 0, "SECRET_KEY placeholder debería fallar"
    assert "SECRET_KEY" in r.stderr
    assert "RuntimeError" in r.stderr


# ── DATABASE_URL (via import app.database, subprocess) ───────────────────

def test_database_url_missing():
    r = _run_python("app.database", {"DATABASE_URL": ""})
    assert r.returncode != 0, "import app.database sin DATABASE_URL debería fallar"
    assert "DATABASE_URL" in r.stderr, f"stderr: {r.stderr}"
    assert "RuntimeError" in r.stderr
