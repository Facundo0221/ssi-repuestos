"""
core/provisioning.py — Alta de tenants (S1-3c).

Crea un tenant completo desde una plantilla:
- tenant (con slug único, validado)
- tenant_modules (copiados de la plantilla, respetando depends_on)
- local "Principal" (siempre, para que el admin tenga local_id)
- usuario root del tenant

Usa `bypass_tenant` para crear el tenant, y después setea
`db.info[TENANT_KEY] = tenant.id` para que `before_flush` asigne
automáticamente el tenant_id a las entidades hijas.

El commit lo hace esta función al final (éxito) o rollback (error).
"""
import re
import uuid
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy.orm import Session

from app import models
from app.auth import hash_password
from app.core import models_platform
from app.core.catalog import TEMPLATES, validate_activation, CatalogError
from app.core.tenant import bypass_tenant, TENANT_KEY, LEGACY_TENANT_SLUG


# Mismo regex que el CHECK de `tenants.slug` en la DB.
SLUG_RE = re.compile(r"^[a-z0-9-]{3,40}$")
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{3,30}$")
RESERVED_SLUGS = frozenset({LEGACY_TENANT_SLUG})
MIN_PASSWORD_LEN = 10


# ── Excepciones ─────────────────────────────────────────────────────────

class ProvisioningError(Exception):
    """Error base de provisioning."""

class InvalidSlugError(ProvisioningError):
    pass

class SlugExistsError(ProvisioningError):
    pass

class TemplateNotFoundError(ProvisioningError):
    pass

class InvalidUsernameError(ProvisioningError):
    pass

class WeakPasswordError(ProvisioningError):
    pass

class InvalidNombreError(ProvisioningError):
    pass


# ── Resultado ───────────────────────────────────────────────────────────

@dataclass
class ProvisionResult:
    """
    Resultado del provisioning.

    Solo contiene primitivos (no objetos ORM) porque el `with bypass_tenant`
    interno hace expire_all() al salir, y acceder a atributos de objetos ORM
    después levanta TenantContextError (no hay tenant ni bypass en la sesión).
    """
    tenant_id: uuid.UUID
    tenant_slug: str
    tenant_nombre: str
    local_id: int
    local_nombre: str
    admin_user_id: int
    admin_username: str
    admin_rol: str
    admin_activo: bool
    admin_local_id: int
    modules_enabled: list[str] = field(default_factory=list)
    modules_disabled: list[str] = field(default_factory=list)


# ── Validaciones de entrada (sin DB) ────────────────────────────────────

def _validate_inputs(
    slug: str,
    nombre: str,
    template_name: str,
    admin_username: str,
    admin_password: str,
) -> None:
    """Valida formato de los inputs. No toca la DB."""
    if not SLUG_RE.match(slug):
        raise InvalidSlugError(
            f"Slug inválido: '{slug}'. Debe tener 3-40 caracteres, "
            f"solo minúsculas, dígitos y guiones ([a-z0-9-])."
        )
    if slug in RESERVED_SLUGS:
        raise InvalidSlugError(f"Slug '{slug}' está reservado.")
    if not nombre or not (1 <= len(nombre) <= 100):
        raise InvalidNombreError(
            f"Nombre inválido: debe tener 1-100 caracteres (recibido: {len(nombre) if nombre else 0})."
        )
    if template_name not in TEMPLATES:
        raise TemplateNotFoundError(
            f"Plantilla desconocida: '{template_name}'. "
            f"Disponibles: {sorted(TEMPLATES)}."
        )
    if not USERNAME_RE.match(admin_username):
        raise InvalidUsernameError(
            f"Username inválido: '{admin_username}'. Debe tener 3-30 caracteres, "
            f"letras, números, punto, guión o guión bajo."
        )
    if not admin_password or len(admin_password) < MIN_PASSWORD_LEN:
        raise WeakPasswordError(
            f"Contraseña débil: debe tener al menos {MIN_PASSWORD_LEN} caracteres."
        )


# ── Provisioning ────────────────────────────────────────────────────────

def provision_tenant(
    db: Session,
    *,
    slug: str,
    nombre: str,
    template_name: str,
    admin_username: str,
    admin_password: str,
    dry_run: bool = False,
) -> Optional[ProvisionResult]:
    """
    Crea un tenant completo desde una plantilla.

    Si `dry_run=True`, valida todo pero no toca la DB ni commitea.
    Devuelve `None` en dry-run, el `ProvisionResult` en éxito.

    Lanza `ProvisioningError` (o subclase) si algo falla.
    """
    # 1. Validaciones de formato (sin DB)
    _validate_inputs(slug, nombre, template_name, admin_username, admin_password)

    if dry_run:
        return None

    # 2. Todo lo que toca la DB va en bypass_tenant
    with bypass_tenant(db):
        try:
            # 2.1 Slug no debe existir
            if db.query(models_platform.Tenant).filter(
                models_platform.Tenant.slug == slug
            ).first():
                raise SlugExistsError(f"Ya existe un tenant con slug '{slug}'.")

            # 2.2 Template debe estar en la DB (lo carga seed_catalog)
            tpl = db.query(models_platform.Template).filter(
                models_platform.Template.name == template_name
            ).first()
            if not tpl:
                raise TemplateNotFoundError(
                    f"Plantilla '{template_name}' no está en la DB. "
                    f"Corré `docker compose run --rm migrate python -m app.seed` primero."
                )

            # 2.3 Template debe tener template_modules cargados
            tms = db.query(models_platform.TemplateModule).filter(
                models_platform.TemplateModule.template_id == tpl.id
            ).all()
            if not tms:
                raise ProvisioningError(
                    f"Plantilla '{template_name}' no tiene módulos cargados. "
                    f"Corré `python -m app.seed` primero."
                )

            # 2.4 Crear tenant
            tenant = models_platform.Tenant(
                slug=slug,
                nombre=nombre,
                template_id=tpl.id,
                status="active",
            )
            db.add(tenant)
            db.flush()  # tenant.id disponible

            # 2.5 CLAVE: setear el tenant en la sesión para que before_flush
            #     asigne el tenant_id correcto a las entidades hijas.
            db.info[TENANT_KEY] = tenant.id

            # 2.6 Copiar template_modules a tenant_modules
            modules_by_id = {
                m.id: m for m in db.query(models_platform.Module).all()
            }
            modules_enabled: list[str] = []
            modules_disabled: list[str] = []

            for tm in tms:
                module = modules_by_id.get(tm.module_id)
                if not module:
                    raise ProvisioningError(
                        f"Plantilla '{template_name}' referencia module_id={tm.module_id} "
                        f"que no existe en la DB."
                    )
                enabled = tm.status in ("obligatorio", "por_defecto")
                db.add(models_platform.TenantModule(
                    tenant_id=tenant.id,
                    module_id=tm.module_id,
                    status="on" if enabled else "off",
                ))
                if enabled:
                    modules_enabled.append(module.name)
                else:
                    modules_disabled.append(module.name)

            # 2.7 Validar que los módulos ON respeten depends_on
            enabled_set = set(modules_enabled)
            for module_name in modules_enabled:
                try:
                    validate_activation(module_name, enabled_set)
                except CatalogError as e:
                    raise ProvisioningError(
                        f"Plantilla '{template_name}' inválida: {e}"
                    )

            # 2.8 Crear local "Principal" (siempre, para que el admin tenga local_id)
            local_principal = models.Local(
                tenant_id=tenant.id,
                nombre="Principal",
                activo=True,
            )
            db.add(local_principal)
            db.flush()

            # 2.9 Crear admin (root del tenant)
            admin_user = models.Usuario(
                tenant_id=tenant.id,
                username=admin_username,
                password_hash=hash_password(admin_password),
                nombre_real=admin_username,
                rol="root",
                local_id=local_principal.id,
                activo=True,
            )
            db.add(admin_user)
            db.commit()
            db.refresh(tenant)
            db.refresh(admin_user)
            db.refresh(local_principal)

            # Extraer los primitivos ANTES de salir del `with bypass_tenant`,
            # porque __exit__ hace expire_all() y después no podríamos
            # acceder a los atributos sin un tenant en la sesión.
            result = ProvisionResult(
                tenant_id=tenant.id,
                tenant_slug=tenant.slug,
                tenant_nombre=tenant.nombre,
                local_id=local_principal.id,
                local_nombre=local_principal.nombre,
                admin_user_id=admin_user.id,
                admin_username=admin_user.username,
                admin_rol=admin_user.rol,
                admin_activo=admin_user.activo,
                admin_local_id=admin_user.local_id,
                modules_enabled=list(modules_enabled),
                modules_disabled=list(modules_disabled),
            )

        except Exception:
            db.rollback()
            raise

    return result
