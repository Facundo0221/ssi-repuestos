"""
check_schema.py — Compara models.py con el esquema real de la DB.

Detecta diferencias: tablas faltantes, columnas extra, índices, CHECKs.
Hace de "test" hasta que lleguen los pytest en S0-4.

Uso:
    docker compose run --rm migrate python -m scripts.check_schema

Salida:
    exit 0 + "✓ Esquema alineado (models.py == DB)"
    exit 1 + lista de diferencias
"""
import os
import sys

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from app.database import Base
from app import models  # noqa: F401 — importa para popular Base.metadata
from app.core import models_platform  # noqa: F401 — tablas de plataforma


def main() -> int:
    url = os.getenv("DATABASE_URL")
    if not url:
        print("ERROR: DATABASE_URL no configurada", file=sys.stderr)
        return 1

    engine = create_engine(url)
    with engine.connect() as conn:
        ctx = MigrationContext.configure(conn)
        diff = compare_metadata(ctx, Base.metadata)

    if diff:
        print(f"✗ Se detectaron {len(diff)} diferencias entre models.py y la DB:")
        for d in diff:
            print(f"  - {d}")
        return 1

    print("✓ Esquema alineado (models.py == DB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
