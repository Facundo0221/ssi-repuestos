"""
core/validators.py — Validaciones de pertenencia al tenant (S1-3d).

Un id que llega en el body/form (local_id, etc.) puede apuntar a un objeto de
OTRO tenant: la FK de Postgres lo acepta igual. Estos helpers lo rechazan
antes de escribir. Responden 404 (no 403) para no revelar que el objeto existe.
"""
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.tenant import require_tenant_id


def validar_local(db: Session, local_id: int):
    """Devuelve el Local si existe en el tenant de la sesión; si no, 404."""
    from app.models import Local  # import local: evita ciclos con app.models

    tid = require_tenant_id(db)
    local = db.query(Local).filter_by(id=local_id, tenant_id=tid).first()
    if local is None:
        raise HTTPException(status_code=404, detail="Local no encontrado")
    return local
