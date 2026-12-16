"""
core/modules.py — Consulta de módulos activados por tenant (S1-4).

Lee `tenant_modules` para saber si un módulo está ON para el tenant
actual de la sesión. Se usa para hacer comportamiento condicional:
- Ventas: descuenta stock solo si `inventario` está ON.
- Ajuste de stock: 403 si `inventario` está OFF.
- Importación: skip stock_local si `inventario` está OFF.

Fail-closed: si el módulo no está configurado en `tenant_modules`, se
asume OFF. Si no hay tenant en la sesión, lanza TenantContextError
(mismo patrón que require_tenant_id).

`require_module(nombre)` (más abajo) es la dependency de FastAPI que gatea routers
(403 module_disabled) y cachea el resultado por (tenant, módulo) en la sesión del request.
`is_module_enabled` lee de DB: la query es O(1) por el índice único (tenant_id, module_id).
"""
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.core import models_platform
from app.core.tenant import require_tenant_id, TENANT_KEY
from app.database import get_db
from app.auth import get_current_user


def is_module_enabled(db: Session, module_name: str) -> bool:
    """
    True si el módulo está activado para el tenant de la sesión.

    `module_name` es el nombre del módulo en el catálogo: "inventario",
    "usuarios", "ventas", etc. (no el `module_id`).

    Lanza TenantContextError si no hay tenant en la sesión.
    """
    tid = require_tenant_id(db)
    row = db.query(models_platform.TenantModule).join(
        models_platform.Module,
        models_platform.Module.id == models_platform.TenantModule.module_id,
    ).filter(
        models_platform.TenantModule.tenant_id == tid,
        models_platform.Module.name == module_name,
        models_platform.TenantModule.status == "on",
    ).first()
    return row is not None

# ---------------------------------------------------------------------------
# S1-5: dependency de FastAPI para gatear routers por módulo
# ---------------------------------------------------------------------------

def require_module(module_name: str):
    """
    Dependency factory: 403 module_disabled si el módulo está OFF para el
    tenant en sesión.

    - Depends(get_current_user) primero: garantiza db.info[TENANT_KEY] seteado
      antes de consultar tenant_modules (si no, is_module_enabled lanza
      TenantContextError).
    - Cache per-request en db.info["_module_cache"]: el db de get_db es
      per-request (yield + finally close), así que no hay leak entre requests.
    - Fail-closed: is_module_enabled ya devuelve False para módulos no
      configurados → 403. No se toca esa lógica.
    - El closure lleva _module_name para que el test de red de seguridad
      (tests/test_require_module.py) pueda auditar los routers.
    """
    def _dep(
        db: Session = Depends(get_db),
        _user=Depends(get_current_user),
    ) -> None:
        # S1-3d: clave (tenant, módulo): si la sesión cambia de tenant
        # (impersonación, tests con as_tenant) no se reutiliza un resultado ajeno.
        tid = db.info.get(TENANT_KEY)
        key = (str(tid) if tid is not None else None, module_name)
        cache = db.info.setdefault("_module_cache", {})
        if key not in cache:
            cache[key] = is_module_enabled(db, module_name)
        if not cache[key]:
            raise HTTPException(status_code=403, detail="module_disabled")

    _dep._module_name = module_name
    return _dep


# ---------------------------------------------------------------------------
# Track A: estado de TODOS los modulos del catalogo para el tenant en sesion
# ---------------------------------------------------------------------------

def get_all_modules_status(db: Session) -> dict[str, bool]:
    """{module_name: enabled} para todos los modulos del catalogo.

    Misma regla que is_module_enabled (fila en tenant_modules con status "on");
    fail-closed: sin fila -> False. `modules` es de plataforma (sin RLS), asi que
    aparecen todos; `tenant_modules` se filtra por tenant (y por RLS).
    Puebla db.info["_module_cache"] con la misma clave que require_module.
    """
    tid = require_tenant_id(db)
    nombres = [n for (n,) in db.query(models_platform.Module.name).all()]
    activos = {
        n for (n,) in db.query(models_platform.Module.name).join(
            models_platform.TenantModule,
            models_platform.Module.id == models_platform.TenantModule.module_id,
        ).filter(
            models_platform.TenantModule.tenant_id == tid,
            models_platform.TenantModule.status == "on",
        ).all()
    }
    cache = db.info.setdefault("_module_cache", {})
    resultado: dict[str, bool] = {}
    for nombre in sorted(nombres):
        resultado[nombre] = nombre in activos
        cache[(str(tid), nombre)] = resultado[nombre]
    return resultado
