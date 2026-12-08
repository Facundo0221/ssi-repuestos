"""
test_schema.py — Test de alineación del esquema (S0-3).

Verifica que `scripts.check_schema` corre sin detectar drift entre
models.py y la DB de test (que se migró con alembic upgrade head).

Si este test falla, significa que models.py cambió sin una migración
nueva, y el baseline quedó desactualizado.
"""
import os
import subprocess
import sys
from pathlib import Path


def test_schema_alineado_contra_db_migrada():
    """
    check_schema debe retornar exit 0 contra la DB de test migrada.

    Corre como subprocess para no contaminar la sesión de pytest.
    """
    r = subprocess.run(
        [sys.executable, "-m", "scripts.check_schema"],
        env=os.environ.copy(),
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parent.parent,
    )
    assert r.returncode == 0, (
        f"check_schema falló con exit code {r.returncode}.\n"
        f"stdout: {r.stdout}\n"
        f"stderr: {r.stderr}\n"
        f"Sugerencia: si models.py cambió, generá una migración con "
        f"`alembic revision --autogenerate -m 'descripcion'`."
    )
    assert "alineado" in r.stdout.lower() or "✓" in r.stdout, (
        f"Output inesperado de check_schema:\n{r.stdout}"
    )


def test_alembic_version_es_head():
    """Verifica que la DB de test está en la última revisión de Alembic.

    La revisión se obtiene dinámicamente del directorio de migraciones
    (no hardcodeada), así el test no rompe cada vez que se agrega una
    migración nueva.
    """
    from sqlalchemy import create_engine, text
    from alembic.script import ScriptDirectory
    from alembic.config import Config

    url = os.getenv("DATABASE_URL")
    assert url, "DATABASE_URL no configurada"

    # Head dinámico desde el directorio de migraciones
    cfg = Config("alembic.ini")
    script = ScriptDirectory.from_config(cfg)
    head = script.get_current_head()
    assert head is not None, "No se encontró ninguna revisión head en migrations/"

    # Versión en la DB
    engine = create_engine(url)
    with engine.connect() as conn:
        result = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()

    assert result == head, (
        f"alembic_version es {result}, se esperaba {head} (head actual). "
        f"Corré 'alembic upgrade head' contra la DB de test."
    )
