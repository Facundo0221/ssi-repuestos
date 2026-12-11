"""
scripts/cli_provision.py — CLI para crear tenants (S1-3c).

Uso:
    docker compose run --rm migrate python -m app.scripts.cli_provision \\
        --slug polleria-juan \\
        --nombre "Pollería de Juan" \\
        --template venta-productos \\
        --admin-user juan \\
        --admin-password "password-seguro"

La contraseña se puede pasar por variable de entorno (recomendado):
    PROVISION_PASSWORD=... docker compose run --rm migrate python -m app.scripts.cli_provision ...

Plantillas aceptadas (aliases):
    repuestos | venta-productos | generica
    (también los nombres exactos del catálogo: "Repuestos", "Venta de productos", "Genérica")

Exit codes:
    0 — éxito
    1 — error de provisioning (slug duplicado, template inexistente, etc.)
    2 — error de argumentos (argparse)
"""
import argparse
import os
import sys

from app.database import SessionLocal
from app.core.catalog import TEMPLATES
from app.core.provisioning import (
    provision_tenant,
    ProvisioningError,
    ProvisionResult,
)


# Aliases de plantillas: el usuario puede escribir kebab-case o el nombre exacto.
TEMPLATE_ALIASES = {
    "repuestos": "Repuestos",
    "venta-productos": "Venta de productos",
    "venta_productos": "Venta de productos",
    "generica": "Genérica",
    "genérica": "Genérica",
    # Nombres exactos del catálogo
    "Repuestos": "Repuestos",
    "Venta de productos": "Venta de productos",
    "Genérica": "Genérica",
}


def _parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="cli_provision",
        description="Alta de un tenant (S1-3c).",
    )
    parser.add_argument("--slug", required=True,
                        help="Código de negocio (3-40 chars, [a-z0-9-])")
    parser.add_argument("--nombre", required=True,
                        help="Nombre del negocio (1-100 chars)")
    parser.add_argument("--template", required=True,
                        help="Plantilla: repuestos | venta-productos | generica "
                             "(o el nombre exacto del catálogo)")
    parser.add_argument("--admin-user", required=True,
                        help="Username del admin del tenant (3-30 chars)")
    parser.add_argument("--admin-password", default=None,
                        help="Contraseña del admin (10+ chars). Si no se pasa, "
                             "se lee de la variable de entorno PROVISION_PASSWORD.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Solo validar, no crear nada.")
    return parser.parse_args(argv)


def _resolve_template(name: str) -> str:
    """Traduce el alias (kebab-case) al nombre exacto del catálogo."""
    if name in TEMPLATE_ALIASES:
        return TEMPLATE_ALIASES[name]
    if name in TEMPLATES:
        return name
    raise ProvisioningError(
        f"Plantilla desconocida: '{name}'. "
        f"Aliases válidos: {sorted(k for k in TEMPLATE_ALIASES if '-' in k or 'é' not in k)}. "
        f"O pasá el nombre exacto del catálogo: {sorted(TEMPLATES)}."
    )


def _get_password(args) -> str:
    pw = args.admin_password or os.getenv("PROVISION_PASSWORD")
    if not pw:
        raise ProvisioningError(
            "Falta la contraseña. Pasala con --admin-password o seteá "
            "la variable de entorno PROVISION_PASSWORD."
        )
    return pw


def _print_result(r: ProvisionResult) -> None:
    """Imprime el resultado del provisioning (todos los campos son primitivos)."""
    print()
    print(f"✅ Tenant '{r.tenant_slug}' creado exitosamente.")
    print()
    print(f"  Tenant ID:    {r.tenant_id}")
    print(f"  Nombre:       {r.tenant_nombre}")
    print(f"  Local:        {r.local_nombre} (ID: {r.local_id})")
    print(f"  Admin user:   {r.admin_username} (ID: {r.admin_user_id})")
    mod_on = ', '.join(r.modules_enabled) if r.modules_enabled else '(ninguno)'
    mod_off = ', '.join(r.modules_disabled) if r.modules_disabled else '(ninguno)'
    print(f"  Módulos ON:   {mod_on}")
    print(f"  Módulos OFF:  {mod_off}")
    print()
    print("  Login:")
    print(f"    negocio: {r.tenant_slug}")
    print(f"    usuario: {r.admin_username}")
    print(f"    (la contraseña que ingresaste)")


def main(argv=None) -> int:
    args = _parse_args(argv)

    # 1. Validaciones que no necesitan DB
    try:
        template_name = _resolve_template(args.template)
        password = _get_password(args)
    except ProvisioningError as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        return 1

    if args.dry_run:
        # Dry-run: validar formato sin tocar DB
        db = SessionLocal()
        try:
            provision_tenant(
                db,
                slug=args.slug,
                nombre=args.nombre,
                template_name=template_name,
                admin_username=args.admin_user,
                admin_password=password,
                dry_run=True,
            )
        except ProvisioningError as e:
            print(f"❌ Error de validación: {e}", file=sys.stderr)
            return 1
        finally:
            db.close()
        print("✅ Validación OK. Dry-run: no se creó nada.")
        return 0

    # 2. Provisioning real
    db = SessionLocal()
    try:
        result = provision_tenant(
            db,
            slug=args.slug,
            nombre=args.nombre,
            template_name=template_name,
            admin_username=args.admin_user,
            admin_password=password,
        )
    except ProvisioningError as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()

    _print_result(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
