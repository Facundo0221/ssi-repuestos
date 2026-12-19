"""Track A: configuracion del tenant para el frontend.

GET /tenant/config: slug/nombre del tenant, estado de los modulos y datos del
usuario. NO se gatea con require_module: es lo que el frontend usa para decidir
que mostrar (gatearlo seria circular).
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.core import models_platform
from app.core.modules import get_all_modules_status
from app.core.tenant import require_tenant_id
from app.database import get_db

router = APIRouter(prefix="/tenant", tags=["tenant"])


@router.get("/config")
def get_tenant_config(
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    tid = require_tenant_id(db)
    tenant = db.get(models_platform.Tenant, tid)
    if tenant is None:
        raise HTTPException(status_code=404, detail="tenant_not_found")
    return {
        "tenant": {"slug": tenant.slug, "nombre": tenant.nombre},
        "modules": get_all_modules_status(db),
        "usuario": {
            "username": user.username,
            "nombre_real": user.nombre_real,
            "rol": user.rol,
            "local_id": user.local_id,
        },
    }
