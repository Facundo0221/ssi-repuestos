"""
core/models_platform.py — Modelos de la capa plataforma (multi-tenant).

Separados de `app.models` (que son las tablas de negocio de CADA tenant).
Acá viven las tablas que gestionan el SaaS: tenants, templates, modules.

`platform_users` son los admins del panel (no los usuarios de un tenant).
"""
from decimal import Decimal
from sqlalchemy import (
    Column, Integer, String, Numeric, Boolean,
    ForeignKey, DateTime, Text,
    UniqueConstraint, CheckConstraint, text,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


# ── PLANS ────────────────────────────────────────────────────────────────────
class Plan(Base):
    """Plan de suscripción (free/pro/business)."""
    __tablename__ = "plans"

    id               = Column(Integer, primary_key=True)
    code             = Column(String(50), unique=True, nullable=False, index=True)
    name             = Column(String(100), nullable=False)
    price            = Column(Numeric(10, 2), nullable=False, default=Decimal("0"))
    currency         = Column(String(3), nullable=False, server_default="ARS")
    interval         = Column(String(20), nullable=False, server_default="monthly")
    limits           = Column(JSONB, nullable=True)   # {"locales": N, "usuarios": N, "productos": N}
    included_modules = Column(JSONB, nullable=True)   # ["ventas", "catalogo", ...]
    creado_en        = Column(DateTime(timezone=True), server_default=func.now())


# ── TENANTS ──────────────────────────────────────────────────────────────────
class Tenant(Base):
    """
    Un negocio cliente del SaaS. `slug` es el código de negocio que el
    usuario ingresa en el login (ej. "repuestos-centro").
    """
    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint(
            "slug ~ '^[a-z0-9-]{3,40}$'",
            name="tenants_slug_check",
        ),
        CheckConstraint(
            "status IN ('active', 'suspended')",
            name="tenants_status_check",
        ),
    )

    id          = Column(UUID(as_uuid=True), primary_key=True,
                         server_default=text("gen_random_uuid()"))
    slug        = Column(String(40), unique=True, nullable=False, index=True)
    nombre      = Column(String(100), nullable=False)
    template_id = Column(Integer, ForeignKey("templates.id", ondelete="RESTRICT"),
                         nullable=False)
    status        = Column(String(20), nullable=False, server_default="active")
    plan_id       = Column(Integer, ForeignKey("plans.id", ondelete="SET NULL"), nullable=True)
    timezone      = Column(String(50), nullable=False, server_default="America/Argentina/Buenos_Aires")
    currency      = Column(String(3), nullable=False, server_default="ARS")
    locale        = Column(String(10), nullable=False, server_default="es-AR")
    settings      = Column(JSONB, nullable=True)
    trial_ends_at = Column(DateTime(timezone=True), nullable=True)
    creado_en     = Column(DateTime(timezone=True), server_default=func.now())

    template        = relationship("Template", back_populates="tenants")
    plan            = relationship("Plan")
    tenant_modules  = relationship("TenantModule", back_populates="tenant",
                                   cascade="all, delete-orphan")


# ── TEMPLATES ────────────────────────────────────────────────────────────────
class Template(Base):
    """Plantilla de negocio (Repuestos, Venta de productos, Genérica)."""
    __tablename__ = "templates"

    id          = Column(Integer, primary_key=True)
    name        = Column(String(50), unique=True, nullable=False)
    description = Column(Text)
    creado_en   = Column(DateTime(timezone=True), server_default=func.now())

    tenants          = relationship("Tenant", back_populates="template")
    template_modules = relationship("TemplateModule", back_populates="template",
                                    cascade="all, delete-orphan")


# ── MODULES ──────────────────────────────────────────────────────────────────
class Module(Base):
    """
    Catálogo de módulos. Espejo liviano de `core/catalog.py`.
    `available=False` significa "próximamente" (no activable todavía).
    """
    __tablename__ = "modules"

    id          = Column(Integer, primary_key=True)
    name        = Column(String(50), unique=True, nullable=False, index=True)
    description = Column(Text)
    available   = Column(Boolean, nullable=False, server_default="false")
    creado_en   = Column(DateTime(timezone=True), server_default=func.now())

    template_modules = relationship("TemplateModule", back_populates="module")
    tenant_modules   = relationship("TenantModule", back_populates="module")


# ── TEMPLATE_MODULES ─────────────────────────────────────────────────────────
class TemplateModule(Base):
    """
    Estado por defecto de cada módulo en cada plantilla.
    status: 'obligatorio' | 'por_defecto' | 'opcional' | 'off'
    """
    __tablename__ = "template_modules"
    __table_args__ = (
        UniqueConstraint("template_id", "module_id"),
        CheckConstraint(
            "status IN ('obligatorio', 'por_defecto', 'opcional', 'off')",
            name="template_modules_status_check",
        ),
    )

    id          = Column(Integer, primary_key=True)
    template_id = Column(Integer, ForeignKey("templates.id", ondelete="CASCADE"),
                         nullable=False)
    module_id   = Column(Integer, ForeignKey("modules.id", ondelete="CASCADE"),
                         nullable=False)
    status      = Column(String(20), nullable=False)

    template = relationship("Template", back_populates="template_modules")
    module   = relationship("Module",   back_populates="template_modules")


# ── TENANT_MODULES ───────────────────────────────────────────────────────────
class TenantModule(Base):
    """
    Estado real de cada módulo en cada tenant.
    status: 'on' | 'off'
    """
    __tablename__ = "tenant_modules"
    __table_args__ = (
        UniqueConstraint("tenant_id", "module_id"),
        CheckConstraint(
            "status IN ('on', 'off')",
            name="tenant_modules_status_check",
        ),
    )

    id        = Column(Integer, primary_key=True)
    tenant_id = Column(UUID(as_uuid=True),
                       ForeignKey("tenants.id", ondelete="CASCADE"),
                       nullable=False)
    module_id = Column(Integer, ForeignKey("modules.id", ondelete="CASCADE"),
                       nullable=False)
    status    = Column(String(10), nullable=False)

    tenant = relationship("Tenant", back_populates="tenant_modules")
    module = relationship("Module", back_populates="tenant_modules")


# ── PLATFORM_USERS ───────────────────────────────────────────────────────────
class PlatformUser(Base):
    """
    Admins del panel de plataforma. NO son los usuarios de un tenant
    (esos viven en `usuarios`).
    """
    __tablename__ = "platform_users"

    id            = Column(Integer, primary_key=True)
    username      = Column(String(50), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    nombre_real   = Column(String(100))
    email         = Column(String(255), unique=True)
    activo        = Column(Boolean, nullable=False, server_default="true")
    creado_en     = Column(DateTime(timezone=True), server_default=func.now())
