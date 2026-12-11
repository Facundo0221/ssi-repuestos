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

En S1-5 esto se convierte en dependency de FastAPI (`Depends(require_module)`)
y se le agrega caché. En S1-4 leemos de DB directo: la query es O(1)
por el índice único (tenant_id, module_id).
"""
from sqlalchemy.orm import Session

from app.core import models_platform
from app.core.tenant import require_tenant_id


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
