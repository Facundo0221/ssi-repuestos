"""
core/seeds.py — Carga idempotente del catálogo de plataforma.

Lee MODULES y TEMPLATES de core/catalog.py y los escribe en las tablas
`modules`, `templates` y `template_modules`. Corre desde el servicio
`migrate` (docker-compose.yml) después de `alembic upgrade head`.

Idempotente: correrlo dos veces deja el mismo estado. Los módulos y
plantillas se actualizan si su definición cambió; los template_modules
también. Nada se borra.

Además (S1-2) maneja el tenant legacy "motorepuesto": la tienda de repuestos
original. `ensure_legacy_tenant` lo deja existiendo (la migración ya lo crea;
sirve para bases vacías y para los tests, que truncan todo) y
`seed_legacy_tenant` le carga sus tenant_modules desde la plantilla Repuestos.
El resto de los tenants se crean con el flujo de alta (S1-3).
"""
from app.database import SessionLocal
from app.core import models_platform
from app.core.catalog import MODULES, TEMPLATES
from app.models import LEGACY_TENANT_ID, LEGACY_TENANT_SLUG

LEGACY_TEMPLATE_NAME = "Repuestos"
LEGACY_TENANT_NOMBRE = "MotoRepuesto SSI"


def seed_catalog() -> None:
    """
    Upsert de modules, templates y template_modules.

    - modules: inserta si falta, actualiza description/available si cambió.
    - templates: inserta si falta, actualiza description si cambió.
    - template_modules: inserta si falta, actualiza status si cambió.
    """
    db = SessionLocal()
    try:
        # ── 1. Modules ─────────────────────────────────────────────────────
        for name, mod in MODULES.items():
            existing = db.query(models_platform.Module).filter(
                models_platform.Module.name == name
            ).first()
            if existing:
                if (existing.description != mod.description
                        or existing.available != mod.available):
                    existing.description = mod.description
                    existing.available = mod.available
            else:
                db.add(models_platform.Module(
                    name=name,
                    description=mod.description,
                    available=mod.available,
                ))
        db.commit()

        # Cache de módulos por nombre (ya con IDs)
        module_by_name = {
            m.name: m for m in db.query(models_platform.Module).all()
        }

        # ── 2. Templates + TemplateModules ────────────────────────────────
        for tpl_name, tpl in TEMPLATES.items():
            existing_tpl = db.query(models_platform.Template).filter(
                models_platform.Template.name == tpl_name
            ).first()
            if existing_tpl:
                if existing_tpl.description != tpl.description:
                    existing_tpl.description = tpl.description
                tpl_obj = existing_tpl
            else:
                tpl_obj = models_platform.Template(
                    name=tpl_name,
                    description=tpl.description,
                )
                db.add(tpl_obj)
                db.flush()  # para tener tpl_obj.id

            # Upsert template_modules
            for mod_name, status in tpl.module_statuses.items():
                mod_obj = module_by_name.get(mod_name)
                if not mod_obj:
                    # No debería pasar: el validador del catálogo lo impide
                    raise RuntimeError(
                        f"Template '{tpl_name}' referencia módulo desconocido "
                        f"'{mod_name}'."
                    )
                existing_tm = db.query(models_platform.TemplateModule).filter(
                    models_platform.TemplateModule.template_id == tpl_obj.id,
                    models_platform.TemplateModule.module_id == mod_obj.id,
                ).first()
                if existing_tm:
                    if existing_tm.status != status:
                        existing_tm.status = status
                else:
                    db.add(models_platform.TemplateModule(
                        template_id=tpl_obj.id,
                        module_id=mod_obj.id,
                        status=status,
                    ))
        db.commit()

        n_modules = db.query(models_platform.Module).count()
        n_templates = db.query(models_platform.Template).count()
        n_template_modules = db.query(models_platform.TemplateModule).count()
        print(
            f"✓ Catálogo cargado: {n_modules} módulos, "
            f"{n_templates} plantillas, {n_template_modules} template_modules."
        )
    finally:
        db.close()


# ── Tenant legacy (S1-2) ─────────────────────────────────────────────────────

def ensure_legacy_tenant(db) -> models_platform.Tenant:
    """
    Garantiza que existan la plantilla "Repuestos" y el tenant legacy
    (UUID fijo). Idempotente. Hace flush pero NO commit: el commit es del
    llamador. No toca módulos ni template_modules (eso es seed_catalog).
    """
    tenant = db.get(models_platform.Tenant, LEGACY_TENANT_ID)
    if tenant:
        return tenant

    tpl = db.query(models_platform.Template).filter(
        models_platform.Template.name == LEGACY_TEMPLATE_NAME
    ).first()
    if not tpl:
        tpl = models_platform.Template(
            name=LEGACY_TEMPLATE_NAME,
            description=TEMPLATES[LEGACY_TEMPLATE_NAME].description,
        )
        db.add(tpl)
        db.flush()

    tenant = models_platform.Tenant(
        id=LEGACY_TENANT_ID,
        slug=LEGACY_TENANT_SLUG,
        nombre=LEGACY_TENANT_NOMBRE,
        template_id=tpl.id,
        status="active",
    )
    db.add(tenant)
    db.flush()
    return tenant


def seed_legacy_tenant() -> None:
    """
    Carga los tenant_modules del tenant legacy a partir de la plantilla
    Repuestos: 'on' si el estado es obligatorio/por_defecto, 'off' si no.

    Solo inserta los que faltan: si alguien ya activó o apagó un módulo del
    legacy, el seed no pisa esa decisión. Requiere seed_catalog() previo.
    """
    db = SessionLocal()
    try:
        tenant = ensure_legacy_tenant(db)

        template_modules = db.query(models_platform.TemplateModule).filter(
            models_platform.TemplateModule.template_id == tenant.template_id
        ).all()
        if not template_modules:
            raise RuntimeError(
                "La plantilla del tenant legacy no tiene módulos: "
                "corré seed_catalog() antes de seed_legacy_tenant()."
            )

        existing = {
            tm.module_id for tm in db.query(models_platform.TenantModule).filter(
                models_platform.TenantModule.tenant_id == tenant.id
            ).all()
        }
        for tm in template_modules:
            if tm.module_id in existing:
                continue
            db.add(models_platform.TenantModule(
                tenant_id=tenant.id,
                module_id=tm.module_id,
                status="on" if tm.status in ("obligatorio", "por_defecto") else "off",
            ))
        db.commit()

        n_on = db.query(models_platform.TenantModule).filter(
            models_platform.TenantModule.tenant_id == tenant.id,
            models_platform.TenantModule.status == "on",
        ).count()
        print(f"✓ Tenant legacy '{tenant.slug}': {n_on} módulos ON.")
    finally:
        db.close()


# ── Plans (S1 Parte 2) ────────────────────────────────────────────────────

_PLANS = [
    {
        "code": "free",
        "name": "Free",
        "price": "0",
        "limits": {"locales": 1, "usuarios": 2, "productos": 50},
        "included_modules": ["usuarios", "catalogo", "ventas"],
    },
    {
        "code": "pro",
        "name": "Pro",
        "price": "5000",
        "limits": {"locales": 5, "usuarios": 10, "productos": 1000},
        "included_modules": [
            "usuarios", "auditoria", "catalogo", "locales", "inventario",
            "ventas", "cierre_caja", "reportes", "historial_precios",
        ],
    },
    {
        "code": "business",
        "name": "Business",
        "price": "15000",
        "limits": None,
        "included_modules": None,  # todos los disponibles
    },
]


def seed_plans() -> None:
    """
    Upsert idempotente de planes (free / pro / business).

    - free:     1 local, 2 usuarios, 50 productos (módulos básicos)
    - pro:      5 locales, 10 usuarios, 1000 productos (todos disponibles)
    - business: sin límites, todos los módulos
    """
    from decimal import Decimal

    db = SessionLocal()
    try:
        for p in _PLANS:
            existing = db.query(models_platform.Plan).filter(
                models_platform.Plan.code == p["code"]
            ).first()
            if existing:
                existing.name = p["name"]
                existing.price = Decimal(p["price"])
                existing.limits = p["limits"]
                existing.included_modules = p["included_modules"]
            else:
                db.add(models_platform.Plan(
                    code=p["code"],
                    name=p["name"],
                    price=Decimal(p["price"]),
                    limits=p["limits"],
                    included_modules=p["included_modules"],
                ))
        db.commit()
        n = db.query(models_platform.Plan).count()
        print(f"✓ Planes cargados: {n} ({', '.join(p['code'] for p in _PLANS)})")
    finally:
        db.close()
