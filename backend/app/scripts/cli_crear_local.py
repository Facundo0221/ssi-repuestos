"""
scripts/cli_crear_local.py — Agrega un local a un tenant que ya existe (B7 Locales).

Uso:
    docker compose run --rm migrate python -m app.scripts.cli_crear_local \
        --slug motorepuesto --nombre "Casa Central" [--direccion "Av. Siempre Viva 123"] \
        [--dry-run] [--force]

Cupo: si el plan del tenant define `limits.locales`, no se crea un local nuevo cuando los locales
ACTIVOS ya alcanzan ese tope, salvo con --force (se crea igual y se avisa). Sin plan, o con un plan
sin tope, no hay control. Un local desactivado no ocupa cupo.

Corre como `postgres` (RLS no aplica), asi que el aislamiento depende del codigo: el tenant se fija
con as_tenant() y el count y el INSERT llevan el tenant_id de forma explicita.

Exit codes:
    0 — exito
    1 — error (tenant inexistente, nombre invalido, cupo alcanzado)
    2 — error de argumentos (argparse)
"""
import argparse
import sys
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from app import models
from app.core import models_platform
from app.core.tenant import as_tenant, bypass_tenant
from app.database import SessionLocal

NOMBRE_MAX = 100
DIRECCION_MAX = 255


class LocalError(Exception):
    """Error base de la CLI de locales."""


class TenantNoEncontradoError(LocalError):
    pass


class NombreInvalidoError(LocalError):
    pass


class CupoAlcanzadoError(LocalError):
    pass


@dataclass
class LocalCreado:
    """Solo primitivos (nada de objetos ORM: la sesion se cierra al terminar)."""
    tenant_slug: str
    nombre: str
    direccion: Optional[str]
    local_id: Optional[int]  # None en dry-run
    activos_antes: int
    limite: Optional[int]  # None = sin tope
    plan_code: Optional[str]
    excedio_cupo: bool
    dry_run: bool


def crear_local(
    db: Session,
    *,
    slug: str,
    nombre: str,
    direccion: Optional[str] = None,
    force: bool = False,
    dry_run: bool = False,
) -> LocalCreado:
    nombre = (nombre or "").strip()
    direccion = (direccion or "").strip() or None
    if not (1 <= len(nombre) <= NOMBRE_MAX):
        raise NombreInvalidoError(f"Nombre invalido: debe tener 1-{NOMBRE_MAX} caracteres.")
    if direccion is not None and len(direccion) > DIRECCION_MAX:
        raise NombreInvalidoError(f"Direccion invalida: maximo {DIRECCION_MAX} caracteres.")

    # tenants y plans son tablas de plataforma: se leen fuera del contexto de un tenant.
    with bypass_tenant(db):
        tenant = db.query(models_platform.Tenant).filter(models_platform.Tenant.slug == slug).first()
        if tenant is None:
            raise TenantNoEncontradoError(f"No existe un tenant con slug '{slug}'.")
        tid = tenant.id
        tenant_slug = tenant.slug
        limite = None
        plan_code = None
        if tenant.plan_id is not None:
            plan = db.get(models_platform.Plan, tenant.plan_id)
            if plan is not None:
                plan_code = plan.code
                if plan.limits:
                    limite = plan.limits.get("locales")

    try:
        as_tenant(db, tid)
        activos = (
            db.query(models.Local)
            .filter(models.Local.tenant_id == tid, models.Local.activo.is_(True))
            .count()
        )
        excede = limite is not None and activos >= limite
        if excede and not force:
            raise CupoAlcanzadoError(
                f"Cupo alcanzado: {activos} de {limite} locales activos (plan '{plan_code}'). "
                f"Usa --force para crearlo igual."
            )
        local_id = None
        if not dry_run:
            local = models.Local(tenant_id=tid, nombre=nombre, direccion=direccion, activo=True)
            db.add(local)
            db.commit()
            db.refresh(local)
            local_id = local.id
    except Exception:
        db.rollback()
        raise

    return LocalCreado(
        tenant_slug=tenant_slug,
        nombre=nombre,
        direccion=direccion,
        local_id=local_id,
        activos_antes=activos,
        limite=limite,
        plan_code=plan_code,
        excedio_cupo=excede,
        dry_run=dry_run,
    )


def _parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="cli_crear_local", description="Agrega un local a un tenant (B7).")
    parser.add_argument("--slug", required=True, help="Codigo de negocio del tenant")
    parser.add_argument("--nombre", required=True, help=f"Nombre del local (1-{NOMBRE_MAX} caracteres)")
    parser.add_argument("--direccion", default=None, help=f"Direccion (opcional, hasta {DIRECCION_MAX} caracteres)")
    parser.add_argument("--dry-run", action="store_true", help="Solo validar y mostrar que se haria.")
    parser.add_argument("--force", action="store_true", help="Crear aunque se supere el cupo del plan.")
    return parser.parse_args(argv)


def _print_result(r: LocalCreado) -> None:
    cupo = "sin tope" if r.limite is None else f"{r.activos_antes} de {r.limite} activos antes de crear"
    print()
    if r.dry_run:
        print(f"Dry-run: se crearia el local '{r.nombre}' en '{r.tenant_slug}'. No se creo nada.")
    else:
        print(f"Local '{r.nombre}' creado en '{r.tenant_slug}' (ID: {r.local_id}).")
    if r.direccion:
        print(f"  Direccion: {r.direccion}")
    print(f"  Cupo: {cupo}" + (f" (plan '{r.plan_code}')" if r.plan_code else " (sin plan)"))
    if r.excedio_cupo:
        print("  AVISO: se supero el cupo del plan (--force).")


def main(argv=None) -> int:
    args = _parse_args(argv)
    db = SessionLocal()
    try:
        r = crear_local(
            db,
            slug=args.slug,
            nombre=args.nombre,
            direccion=args.direccion,
            force=args.force,
            dry_run=args.dry_run,
        )
    except LocalError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()
    _print_result(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
