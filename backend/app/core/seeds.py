"""
core/seeds.py — Carga idempotente del catálogo de plataforma.

Lee MODULES y TEMPLATES de core/catalog.py y los escribe en las tablas
`modules`, `templates` y `template_modules`. Corre desde el servicio
`migrate` (docker-compose.yml) después de `alembic upgrade head`.

Idempotente: correrlo dos veces deja el mismo estado. Los módulos y
plantillas se actualizan si su definición cambió; los template_modules
también. Nada se borra.

NO maneja tenant_modules (eso se crea por tenant al dar de alta).
"""
from app.database import SessionLocal
from app.core import models_platform
from app.core.catalog import MODULES, TEMPLATES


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
