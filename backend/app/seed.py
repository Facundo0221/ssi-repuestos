"""
seed.py — Datos de producción del MotorRepuesto SSI.

Se corre UNA VEZ en el arranque (servicio `migrate` del compose),
después de `alembic upgrade head`. Idempotente: si el root ya existe,
no lo duplica.

Uso manual:
    docker compose run --rm backend python -m app.seed
"""
import os

from app.auth import hash_password
from app.database import SessionLocal
from app.core.seeds import seed_catalog, seed_legacy_tenant, ensure_legacy_tenant, seed_plans
from app.core.tenant import as_tenant
from app import models


def seed_root_user() -> None:
    """
    Crea el usuario root del tenant legacy si no existe. Falla si ROOT_PASSWORD
    no está configurada o es insegura.

    Desde S1-2 el root pertenece a un tenant (el legacy "motorepuesto"); el
    username es único por tenant, no global.
    """
    pw = os.getenv("ROOT_PASSWORD")
    if not pw:
        raise RuntimeError("ROOT_PASSWORD no está definida en .env de la raíz")
    if len(pw) < 10 or pw.startswith("cambia_esto") or pw == "root1234":
        raise RuntimeError(
            "ROOT_PASSWORD no configurada o insegura. "
            "Definila en el .env de la raíz (mínimo 10 caracteres, distinta del ejemplo)."
        )

    db = SessionLocal()
    try:
        tenant = ensure_legacy_tenant(db)
        as_tenant(db, tenant.id)  # S1-3a: las consultas a `usuarios` exigen tenant en la sesión
        if not db.query(models.Usuario).filter(
            models.Usuario.tenant_id == tenant.id,
            models.Usuario.username == "root",
        ).first():
            db.add(models.Usuario(
                tenant_id=tenant.id,
                username="root",
                password_hash=hash_password(pw),
                nombre_real="Administrador",
                rol="root",
                activo=True,
            ))
            db.commit()
            print("✓ Usuario root creado (password desde ROOT_PASSWORD env)")
        else:
            print("✓ Usuario root ya existe.")
    finally:
        db.close()


def seed_all() -> None:
    """Corre todos los seeds de producción. Idempotente."""
    seed_catalog()
    seed_plans()
    seed_legacy_tenant()
    seed_root_user()


if __name__ == "__main__":
    seed_all()
