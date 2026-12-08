"""
core/catalog.py — Catálogo de módulos y plantillas.

Fuente de verdad para:
- Los 20 módulos del producto (12 disponibles, 8 "próximamente").
- Las dependencias entre módulos.
- Las 3 plantillas oficiales y el estado por defecto de cada módulo.

Los seeds (core/seeds.py) escriben este catálogo en las tablas `modules`,
`templates` y `template_modules`. La migración solo crea las tablas; el
catálogo vive en código para que cambiar una plantilla sea un commit
revisable.

Validadores:
- validate_activation: rechaza activar un módulo con deps apagadas o
  con available=False.
- validate_deactivation: rechaza desactivar un módulo obligatorio o con
  otros módulos ON que dependan de él.
"""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ModuleDef:
    """Definición inmutable de un módulo del catálogo."""
    name: str
    description: str
    available: bool
    depends_on: tuple[str, ...] = ()


# ── Los 20 módulos ──────────────────────────────────────────────────────────
# 12 available=True (ya existen en el código, total o parcialmente).
#  8 available=False ("próximamente", no se pueden activar todavía).

MODULES: dict[str, ModuleDef] = {
    # ── Disponibles ────────────────────────────────────────────────────────
    "usuarios": ModuleDef(
        "usuarios", "Usuarios y roles del negocio", True,
    ),
    "auditoria": ModuleDef(
        "auditoria", "Log de operaciones", True,
        depends_on=("usuarios",),
    ),
    "catalogo": ModuleDef(
        "catalogo", "Productos, categorías y subcategorías", True,
    ),
    "locales": ModuleDef(
        "locales", "Sucursales del negocio", True,
    ),
    "inventario": ModuleDef(
        "inventario", "Stock por local", True,
        depends_on=("catalogo", "locales"),
    ),
    "ventas": ModuleDef(
        "ventas", "Ventas / POS", True,
        depends_on=("catalogo", "usuarios", "locales"),
    ),
    "cierre_caja": ModuleDef(
        "cierre_caja", "Cierre de caja diario", True,
        depends_on=("ventas",),
    ),
    "reportes": ModuleDef(
        "reportes", "Reportes y estadísticas", True,
        depends_on=("ventas",),
    ),
    "medios_pago": ModuleDef(
        "medios_pago", "Medios de pago (efectivo, tarjeta, etc.)", True,
        depends_on=("ventas",),
    ),
    "historial_precios": ModuleDef(
        "historial_precios", "Auditoría de cambios de precio", True,
        depends_on=("catalogo", "usuarios"),
    ),
    "importacion": ModuleDef(
        "importacion", "Importar productos desde archivos", True,
        depends_on=("catalogo",),
    ),
    "compatibilidades": ModuleDef(
        "compatibilidades", "Compatibilidad producto-moto", True,
        depends_on=("catalogo",),
    ),

    # ── Próximamente ───────────────────────────────────────────────────────
    "campos_personalizados": ModuleDef(
        "campos_personalizados", "Campos custom por producto", False,
        depends_on=("catalogo",),
    ),
    "venta_por_peso": ModuleDef(
        "venta_por_peso", "Venta por kg (solo si inventario activo)", False,
        depends_on=("ventas", "catalogo"),
    ),
    "codigo_barras": ModuleDef(
        "codigo_barras", "Escaneo de código de barras", False,
        depends_on=("catalogo",),
    ),
    "ofertas": ModuleDef(
        "ofertas", "Ofertas y descuentos automáticos", False,
        depends_on=("catalogo", "ventas"),
    ),
    "clientes": ModuleDef(
        "clientes", "Directorio de clientes + historial de compras", False,
        depends_on=("ventas",),
    ),
    "proveedores_compras": ModuleDef(
        "proveedores_compras", "Proveedores y órdenes de compra", False,
        depends_on=("catalogo", "inventario"),
    ),
    "variantes": ModuleDef(
        "variantes", "Variantes de producto (talle, color)", False,
        depends_on=("catalogo",),
    ),
    "vencimientos_lotes": ModuleDef(
        "vencimientos_lotes", "Lotes y fechas de vencimiento", False,
        depends_on=("inventario",),
    ),
}


# ── Plantillas ──────────────────────────────────────────────────────────────
# Estados posibles en template_modules:
#   'obligatorio'  → ON, no se puede apagar
#   'por_defecto'  → ON, se puede apagar
#   'opcional'     → OFF, se puede activar
#   'off'          → OFF, no se puede activar (módulo no aplica o available=False)


@dataclass(frozen=True)
class TemplateDef:
    """Definición inmutable de una plantilla de negocio."""
    name: str
    description: str
    module_statuses: dict[str, str]


TEMPLATES: dict[str, TemplateDef] = {
    "Repuestos": TemplateDef(
        name="Repuestos",
        description="Tienda de repuestos de motos",
        module_statuses={
            # ON: los 12 available=True
            "usuarios":          "obligatorio",
            "auditoria":         "por_defecto",
            "catalogo":          "por_defecto",
            "locales":           "por_defecto",
            "inventario":        "por_defecto",
            "ventas":            "por_defecto",
            "cierre_caja":       "por_defecto",
            "reportes":          "por_defecto",
            "medios_pago":       "por_defecto",
            "historial_precios": "por_defecto",
            "importacion":       "por_defecto",
            "compatibilidades":  "por_defecto",
            # OFF: los 8 available=False
            "campos_personalizados": "off",
            "venta_por_peso":        "off",
            "codigo_barras":         "off",
            "ofertas":               "off",
            "clientes":              "off",
            "proveedores_compras":   "off",
            "variantes":             "off",
            "vencimientos_lotes":    "off",
        },
    ),
    "Venta de productos": TemplateDef(
        name="Venta de productos",
        description="Pollería / venta sin tracking de stock por unidad",
        module_statuses={
            # ON
            "usuarios":    "obligatorio",
            "auditoria":   "por_defecto",
            "catalogo":    "por_defecto",
            "locales":     "por_defecto",
            "ventas":      "por_defecto",
            "cierre_caja": "por_defecto",
            "reportes":    "por_defecto",
            "medios_pago": "por_defecto",
            # Opcional: inventario está apagado pero se puede activar
            "inventario": "opcional",
            # OFF
            "historial_precios":     "off",
            "importacion":           "off",
            "compatibilidades":      "off",
            "campos_personalizados": "off",
            "venta_por_peso":        "off",
            "codigo_barras":         "off",
            "ofertas":               "off",
            "clientes":              "off",
            "proveedores_compras":   "off",
            "variantes":             "off",
            "vencimientos_lotes":    "off",
        },
    ),
    "Genérica": TemplateDef(
        name="Genérica",
        description="Plantilla mínima para cualquier negocio",
        module_statuses={
            # ON
            "usuarios":  "obligatorio",
            "auditoria": "por_defecto",
            "catalogo":  "por_defecto",
            "locales":   "por_defecto",
            "ventas":    "por_defecto",
            # OFF: todo lo demás
            "inventario":            "off",
            "cierre_caja":           "off",
            "reportes":              "off",
            "medios_pago":           "off",
            "historial_precios":     "off",
            "importacion":           "off",
            "compatibilidades":      "off",
            "campos_personalizados": "off",
            "venta_por_peso":        "off",
            "codigo_barras":         "off",
            "ofertas":               "off",
            "clientes":              "off",
            "proveedores_compras":   "off",
            "variantes":             "off",
            "vencimientos_lotes":    "off",
        },
    ),
}


# ── Validadores ─────────────────────────────────────────────────────────────

class CatalogError(ValueError):
    """Error de validación del catálogo."""


def validate_activation(module_name: str, on_modules: set[str]) -> None:
    """
    Valida que un módulo pueda activarse.
    - El módulo debe existir.
    - Debe estar available=True.
    - Todos sus depends_on deben estar en on_modules.

    `on_modules` es el conjunto de nombres de módulos actualmente ON.
    """
    if module_name not in MODULES:
        raise CatalogError(f"Módulo desconocido: {module_name}")
    mod = MODULES[module_name]
    if not mod.available:
        raise CatalogError(
            f"El módulo '{module_name}' no está disponible todavía "
            f"(available=False)."
        )
    missing = [d for d in mod.depends_on if d not in on_modules]
    if missing:
        raise CatalogError(
            f"No se puede activar '{module_name}': faltan dependencias ON "
            f"{missing}."
        )


def validate_deactivation(
    module_name: str,
    on_modules: set[str],
    template_name: str,
) -> None:
    """
    Valida que un módulo pueda desactivarse.
    - El módulo debe existir.
    - No debe ser obligatorio en la plantilla.
    - Ningún módulo ON debe depender de él.

    `on_modules` incluye el módulo a desactivar (es el estado actual).
    """
    if module_name not in MODULES:
        raise CatalogError(f"Módulo desconocido: {module_name}")
    if template_name not in TEMPLATES:
        raise CatalogError(f"Plantilla desconocida: {template_name}")
    status = TEMPLATES[template_name].module_statuses.get(module_name, "off")
    if status == "obligatorio":
        raise CatalogError(
            f"El módulo '{module_name}' es obligatorio en la plantilla "
            f"'{template_name}' y no se puede desactivar."
        )
    dependents = [
        other for other in on_modules
        if other != module_name
        and module_name in MODULES[other].depends_on
    ]
    if dependents:
        raise CatalogError(
            f"No se puede desactivar '{module_name}': los módulos ON "
            f"{dependents} dependen de él."
        )


def get_available_modules() -> list[str]:
    """Lista de módulos activables (available=True)."""
    return sorted(n for n, m in MODULES.items() if m.available)


def get_unavailable_modules() -> list[str]:
    """Lista de módulos marcados como 'próximamente'."""
    return sorted(n for n, m in MODULES.items() if not m.available)
