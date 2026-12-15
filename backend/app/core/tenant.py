"""
core/tenant.py — Aislamiento por tenant (S1-3a).

Piezas:
- TenantMixin: agrega la columna `tenant_id` (FK a tenants) a las tablas de
  negocio. Marca qué modelos están "scopeados" por tenant.
- Estado en la SESIÓN (`session.info`), no en una ContextVar: FastAPI corre
  dependencias y endpoints síncronos en hilos distintos y una ContextVar
  seteada en la dependencia no llega al endpoint. La sesión sí es la misma
  durante toda la request.
- Hook `do_orm_execute`: a todo SELECT / UPDATE / DELETE del ORM sobre un
  modelo TenantMixin le agrega `tenant_id == <tenant de la sesión>`
  (with_loader_criteria). Cubre mass UPDATE/DELETE, Session.get y cargas
  perezosas de relaciones.
- Hook `before_flush`: completa `tenant_id` en los objetos nuevos y rechaza los
  que traen otro tenant.
- Falla cerrada: consultar tablas de negocio sin tenant en la sesión (y sin
  bypass explícito) levanta TenantContextError.

Lo que NO cubre (se resuelve en S1-3b / Sprint 2):
- SQL crudo (`sql_text(...)`): el ORM no lo intercepta. S1-3b agrega
  `tenant_id` a cada sentencia y un test que vigila que no falte.
- Bulk INSERT vía `session.execute(insert(Modelo), [...])` no pasa por
  before_flush.
- Referencias cruzadas por FK entre tenants: RLS en Sprint 2.
"""
import uuid
from typing import Optional

from sqlalchemy import Column, ForeignKey, event, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Session, declared_attr, with_loader_criteria

from app.core import models_platform


# ── Tenant legacy (puente S1-2 → S1-3b) ──────────────────────────────────────
# UUID fijo de la tienda de repuestos original. El `server_default` de abajo
# se quita en S1-3b, cuando todo el SQL crudo ya pasa tenant_id explícito.
LEGACY_TENANT_ID   = uuid.UUID("00000000-0000-4000-8000-000000000001")
LEGACY_TENANT_SLUG = "motorepuesto"

TENANT_KEY = "tenant_id"
BYPASS_KEY = "tenant_bypass"


class TenantContextError(RuntimeError):
    """Se consultó una tabla de negocio sin tenant en la sesión."""


class TenantMismatchError(RuntimeError):
    """Se intentó guardar un objeto de un tenant en la sesión de otro."""


# ── Mixin ────────────────────────────────────────────────────────────────────
class TenantMixin:
    """Columna `tenant_id` + marca de modelo scopeado por tenant."""

    @declared_attr
    def tenant_id(cls):
        return Column(
            UUID(as_uuid=True),
            ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )


# ── Estado del tenant en la sesión ───────────────────────────────────────────
def get_tenant_id(session: Session) -> Optional[uuid.UUID]:
    return session.info.get(TENANT_KEY)


class _Scope:
    """
    Resultado de as_tenant()/bypass_tenant(). Aplica el cambio al construirse
    (se puede llamar como función) y, usado en `with`, restaura el estado
    anterior al salir.
    """

    def __init__(self, session: Session, tenant_id: Optional[uuid.UUID], bypass: bool):
        self._session = session
        self._prev = (session.info.get(TENANT_KEY), session.info.get(BYPASS_KEY, False))
        _apply(session, tenant_id, bypass)

    def __enter__(self):
        return self._session

    def __exit__(self, exc_type, exc, tb):
        # Si el bloque falló no se hace flush (la sesión puede necesitar rollback).
        _apply(self._session, self._prev[0], self._prev[1], flush=exc_type is None)
        return False


def _apply(session: Session, tenant_id: Optional[uuid.UUID], bypass: bool,
           flush: bool = True) -> None:
    """
    Cambia el tenant de la sesión.

    Si el tenant cambia:
    1. flush(): lo pendiente se guarda bajo el tenant con el que se creó (así
       before_flush le asigna el tenant correcto y nada se pierde ni se
       "contagia" al tenant nuevo).
    2. expire_all(): los objetos ya cargados quedan expirados. Sin esto,
       `Session.get()` podría devolver desde el identity map un objeto del
       tenant anterior sin emitir SQL (y por lo tanto sin filtro). Expirados,
       get() vuelve a consultar con el filtro del tenant nuevo y devuelve
       None; leer un atributo de un objeto del tenant anterior levanta
       ObjectDeletedError en vez de filtrar datos.

    En producción el tenant se fija una sola vez por request (sin cambios
    pendientes), así que esto es un no-op.
    """
    if isinstance(tenant_id, str):
        tenant_id = uuid.UUID(tenant_id)
    if session.info.get(TENANT_KEY) != tenant_id:
        if flush:
            session.flush()
        session.expire_all()
    if tenant_id is None:
        session.info.pop(TENANT_KEY, None)
    else:
        session.info[TENANT_KEY] = tenant_id
    session.info[BYPASS_KEY] = bool(bypass)

    # S1-6b: llevar el tenant a Postgres (RLS) si ya hay una transaccion activa y
    # sana. Sin transaccion no se emite SQL (la abre y la configura after_begin);
    # si el bloque fallo (flush=False) tampoco, para no enmascarar la excepcion
    # original con un PendingRollbackError.
    if flush and session.in_transaction() and session.is_active:
        _set_rls_tenant(session.connection(), session.info.get(TENANT_KEY))


def as_tenant(session: Session, tenant_id) -> _Scope:
    """Fija el tenant de la sesión (opcionalmente como `with`, que restaura)."""
    if tenant_id is None:
        raise ValueError("as_tenant requiere un tenant_id; para desactivar el filtro usá bypass_tenant().")
    return _Scope(session, tenant_id, bypass=False)


def bypass_tenant(session: Session) -> _Scope:
    """
    Desactiva el filtro (sin tenant, sin falla cerrada). Para seeds,
    provisioning y tests que necesitan ver todos los tenants. Usado en `with`,
    restaura el tenant anterior al salir.
    """
    return _Scope(session, None, bypass=True)


def resolve_active_tenant(session: Session, slug: str) -> Optional[models_platform.Tenant]:
    """Tenant activo por slug, o None (no existe o está suspendido)."""
    if not slug:
        return None
    return session.query(models_platform.Tenant).filter(
        models_platform.Tenant.slug == slug.strip().lower(),
        models_platform.Tenant.status == "active",
    ).first()


def require_tenant_id(session: Session) -> uuid.UUID:
    """
    Devuelve el tenant_id de la sesión. Levanta TenantContextError si no hay.

    Para usar SIEMPRE en SQL crudo que toca tablas de negocio: el hook
    `do_orm_execute` no intercepta `text()`, así que el filtro de tenant hay
    que pasarlo explícito (AND tenant_id = :tid). Esta función es la forma de
    fallar cerrado en SQL crudo, igual que el hook para ORM.
    """
    tid = session.info.get(TENANT_KEY)
    if tid is None:
        raise TenantContextError(
            "SQL crudo sin tenant en la sesión. "
            "Usá as_tenant(db, tenant_id) antes de ejecutar SQL que toca "
            "tablas de negocio."
        )
    return tid


# ── Hooks ────────────────────────────────────────────────────────────────────
RLS_SETTING = "app.tenant_id"


def _set_rls_tenant(connection, tenant_id: Optional[uuid.UUID]) -> None:
    """
    Lleva el tenant a Postgres para RLS: `app.tenant_id` vale SOLO en la
    transaccion actual (is_local = true). Sin tenant deja '' (las politicas lo
    tratan como NULL -> 0 filas). set_config y no SET LOCAL: SET no admite
    parametros de servidor.
    """
    connection.execute(
        text("SELECT set_config(:k, :v, true)"),
        {"k": RLS_SETTING, "v": "" if tenant_id is None else str(tenant_id)},
    )


@event.listens_for(Session, "after_begin")
def _rls_al_iniciar_transaccion(session: Session, transaction, connection) -> None:
    """
    Cada transaccion nueva arranca con el tenant de la sesion. El setting es
    local a la transaccion: tras un commit a mitad de handler (ventas, importar)
    se pierde, y este hook lo vuelve a fijar.
    """
    tid = session.info.get(TENANT_KEY)
    if tid is not None:
        _set_rls_tenant(connection, tid)


@event.listens_for(Session, "do_orm_execute")
def _filtrar_por_tenant(state) -> None:
    session = state.session
    tid = session.info.get(TENANT_KEY)

    if tid is None:
        if session.info.get(BYPASS_KEY):
            return
        if any(issubclass(m.class_, TenantMixin) for m in state.all_mappers):
            raise TenantContextError(
                "Consulta a tablas de negocio sin tenant en la sesión. "
                "Usá as_tenant(db, tenant_id) (o bypass_tenant(db) en seeds/provisioning)."
            )
        return

    if state.is_select or state.is_update or state.is_delete:
        state.statement = state.statement.options(
            with_loader_criteria(
                TenantMixin,
                lambda cls: cls.tenant_id == tid,
                include_aliases=True,
            )
        )


@event.listens_for(Session, "before_flush")
def _asignar_tenant(session: Session, flush_context, instances) -> None:
    tid = session.info.get(TENANT_KEY)
    if tid is None:
        return
    for obj in session.new:
        if not isinstance(obj, TenantMixin):
            continue
        if obj.tenant_id is None:
            obj.tenant_id = tid
        elif obj.tenant_id != tid:
            raise TenantMismatchError(
                f"{type(obj).__name__} con tenant_id={obj.tenant_id} "
                f"en una sesión del tenant {tid}."
            )
