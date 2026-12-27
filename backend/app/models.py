"""
models.py — Modelos SQLAlchemy para MotorRepuesto SSI
"""
from decimal import Decimal
from sqlalchemy import (
    Column, Integer, String, Numeric, Boolean,
    ForeignKey, DateTime, Text, UniqueConstraint, CheckConstraint
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base
from app.core import models_platform  # noqa: F401 — registra `tenants` para la FK de tenant_id
# TenantMixin agrega `tenant_id` a las 10 tablas de negocio (ver core/tenant.py).
# Las constantes del tenant legacy se re-exportan acá por compatibilidad.
from app.core.tenant import TenantMixin, LEGACY_TENANT_ID, LEGACY_TENANT_SLUG  # noqa: F401


# ── LOCALES ───────────────────────────────────────────────────────────────────
class Local(TenantMixin, Base):
    __tablename__ = "locales"

    id         = Column(Integer, primary_key=True, index=True)
    nombre     = Column(String(100), nullable=False)
    direccion  = Column(String(255))
    activo     = Column(Boolean, default=True)
    creado_en  = Column(DateTime(timezone=True), server_default=func.now())

    usuarios   = relationship("Usuario",  back_populates="local")
    ventas     = relationship("Venta",    back_populates="local")
    stocks     = relationship("StockLocal", back_populates="local")


# ── USUARIOS ──────────────────────────────────────────────────────────────────
class Usuario(TenantMixin, Base):
    __tablename__ = "usuarios"

    id             = Column(Integer, primary_key=True, index=True)
    username       = Column(String(50), nullable=False, index=True)
    password_hash  = Column(String(255), nullable=False)
    nombre_real    = Column(String(100))
    rol            = Column(String(20), default="vendedor")   # root | gerente | vendedor
    local_id       = Column(Integer, ForeignKey("locales.id", ondelete="SET NULL"), nullable=True)
    activo         = Column(Boolean, default=True)
    creado_en      = Column(DateTime(timezone=True), server_default=func.now())
    # password_version invalida los tokens emitidos antes del último cambio de
    # clave: el JWT lleva el claim `pv` y get_current_user exige que coincida.
    password_version    = Column(Integer, nullable=False, default=0, server_default="0")
    password_changed_at = Column(DateTime(timezone=True), nullable=True)  # solo auditoría
    __table_args__ = (
        CheckConstraint("rol IN ('root', 'gerente', 'vendedor')", name="usuarios_rol_check"),
        UniqueConstraint("tenant_id", "username", name="uq_usuarios_tenant_username"),
    )

    local          = relationship("Local",   back_populates="usuarios")
    ventas         = relationship("Venta",   back_populates="usuario")
    ajustes_stock  = relationship("AjusteStock", back_populates="usuario")
    historial_precios = relationship("PrecioHistorial", back_populates="usuario")


# ── CATEGORÍAS ────────────────────────────────────────────────────────────────
class Categoria(TenantMixin, Base):
    __tablename__ = "categorias"

    id           = Column(Integer, primary_key=True, index=True)
    nombre       = Column(String(100), nullable=False)
    descripcion  = Column(Text)
    icono        = Column(String(10))
    creado_en    = Column(DateTime(timezone=True), server_default=func.now())

    subcategorias = relationship("Subcategoria", back_populates="categoria",
                                 cascade="all, delete-orphan")


class Subcategoria(TenantMixin, Base):
    __tablename__ = "subcategorias"

    id           = Column(Integer, primary_key=True, index=True)
    nombre       = Column(String(100), nullable=False)
    categoria_id = Column(Integer, ForeignKey("categorias.id", ondelete="CASCADE"), nullable=False)
    creado_en    = Column(DateTime(timezone=True), server_default=func.now())

    categoria    = relationship("Categoria", back_populates="subcategorias")
    productos    = relationship("Producto",  back_populates="subcategoria")


# ── PRODUCTOS ─────────────────────────────────────────────────────────────────
class Producto(TenantMixin, Base):
    __tablename__ = "productos"

    id                = Column(Integer, primary_key=True, index=True)
    nombre            = Column(String(250), nullable=False)
    descripcion       = Column(Text)

    # Precios
    precio            = Column(Numeric(10, 2), nullable=False)   # precio de VENTA actual
    precio_costo      = Column(Numeric(10, 2))                   # precio de compra/importación
    precio_oferta     = Column(Numeric(10, 2))                   # precio especial temporal
    margen_individual = Column(Numeric(7, 2))                    # % margen aplicado (0 = sin margen)

    # Imagen
    imagen_url        = Column(String(500))

    # Clasificación
    subcategoria_id   = Column(Integer, ForeignKey("subcategorias.id", ondelete="SET NULL"), nullable=True)
    moto_110          = Column(Boolean, default=False)
    moto_150          = Column(Boolean, default=False)
    moto_200          = Column(Boolean, default=False)
    marca             = Column(String(100))
    medida            = Column(String(50))
    codigo_barras     = Column(String(100))

    # Stock global (suma de todos los locales — se mantiene sincronizado)
    stock             = Column(Numeric(10, 3), default=Decimal("0"))  # S1-4b
    stock_minimo      = Column(Numeric(10, 3), default=Decimal("0"))  # S1-4b
    unidad            = Column(String(20), nullable=False, default="unidad", server_default="unidad")

    activo            = Column(Boolean, default=True)
    creado_en         = Column(DateTime(timezone=True), server_default=func.now())
    actualizado_en    = Column(DateTime(timezone=True), server_default=func.now(),
                               onupdate=func.now())

    subcategoria      = relationship("Subcategoria",    back_populates="productos")
    venta_items       = relationship("VentaItem",       back_populates="producto")
    historial_precios = relationship("PrecioHistorial", back_populates="producto",
                                     cascade="all, delete-orphan")
    stocks_locales    = relationship("StockLocal",      back_populates="producto",
                                     cascade="all, delete-orphan")
    ajustes_stock     = relationship("AjusteStock",     back_populates="producto",
                                     cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("tenant_id", "codigo_barras", name="uq_productos_tenant_codigo_barras"),
    )


# ── STOCK POR LOCAL ───────────────────────────────────────────────────────────
class StockLocal(TenantMixin, Base):
    """
    Stock de un producto en un local específico.
    La columna productos.stock es la suma de todos los StockLocal
    y se mantiene sincronizada en cada operación.
    """
    __tablename__ = "stock_local"
    __table_args__ = (
        UniqueConstraint("producto_id", "local_id"),
        CheckConstraint("cantidad >= 0", name="stock_local_cantidad_check"),
    )

    id          = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    local_id    = Column(Integer, ForeignKey("locales.id",   ondelete="CASCADE"), nullable=False)
    cantidad    = Column(Numeric(10, 3), default=Decimal("0"), nullable=False)  # S1-4b

    producto    = relationship("Producto", back_populates="stocks_locales")
    local       = relationship("Local",    back_populates="stocks")


# ── AJUSTE DE STOCK ───────────────────────────────────────────────────────────
class AjusteStock(TenantMixin, Base):
    """Auditoría de cada movimiento manual de stock."""
    __tablename__ = "ajuste_stock"

    id            = Column(Integer, primary_key=True, index=True)
    producto_id   = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    local_id      = Column(Integer, ForeignKey("locales.id",   ondelete="SET NULL"), nullable=True)
    usuario_id    = Column(Integer, ForeignKey("usuarios.id",  ondelete="SET NULL"), nullable=True)
    cantidad      = Column(Numeric(10, 3), nullable=False)  # S1-4b: Decimal (kg)
    stock_antes   = Column(Numeric(10, 3), nullable=False)
    stock_despues = Column(Numeric(10, 3), nullable=False)
    motivo        = Column(String(255))
    creado_en     = Column(DateTime(timezone=True), server_default=func.now())

    producto      = relationship("Producto", back_populates="ajustes_stock")
    local         = relationship("Local")
    usuario       = relationship("Usuario",  back_populates="ajustes_stock")


# ── PRECIO HISTORIAL ──────────────────────────────────────────────────────────
class PrecioHistorial(TenantMixin, Base):
    """Registro de cada cambio de precio para auditoría."""
    __tablename__ = "precio_historial"

    id              = Column(Integer, primary_key=True, index=True)
    producto_id     = Column(Integer, ForeignKey("productos.id", ondelete="CASCADE"), nullable=False)
    usuario_id      = Column(Integer, ForeignKey("usuarios.id",  ondelete="SET NULL"), nullable=True)
    precio_anterior = Column(Numeric(10, 2), nullable=False)
    precio_nuevo    = Column(Numeric(10, 2), nullable=False)
    creado_en       = Column(DateTime(timezone=True), server_default=func.now())

    producto        = relationship("Producto", back_populates="historial_precios")
    usuario         = relationship("Usuario",  back_populates="historial_precios")


# ── VENTAS ────────────────────────────────────────────────────────────────────
class Venta(TenantMixin, Base):
    __tablename__ = "ventas"

    id             = Column(Integer, primary_key=True, index=True)
    local_id       = Column(Integer, ForeignKey("locales.id",   ondelete="RESTRICT"), nullable=False)
    usuario_id     = Column(Integer, ForeignKey("usuarios.id",  ondelete="SET NULL"), nullable=True)
    total          = Column(Numeric(10, 2), nullable=False)
    notas          = Column(Text)
    anulada        = Column(Boolean, default=False)
    medio_pago     = Column(String(20), nullable=True)  # efectivo, transferencia, debito, credito, qr
    anulada_motivo = Column(String(255))
    anulada_en     = Column(DateTime(timezone=True))
    creado_en      = Column(DateTime(timezone=True), server_default=func.now())

    local          = relationship("Local",    back_populates="ventas")
    usuario        = relationship("Usuario",  back_populates="ventas")
    items          = relationship("VentaItem", back_populates="venta",
                                  cascade="all, delete-orphan")

    # Nombres para las respuestas (ticket, historial): evitan que el cliente tenga que resolverlos.
    @property
    def local_nombre(self):
        return self.local.nombre if self.local else None

    @property
    def vendedor_nombre(self):
        return (self.usuario.nombre_real or self.usuario.username) if self.usuario else None


class VentaItem(TenantMixin, Base):
    __tablename__ = "venta_items"

    id              = Column(Integer, primary_key=True, index=True)
    venta_id        = Column(Integer, ForeignKey("ventas.id",    ondelete="CASCADE"), nullable=False)
    producto_id     = Column(Integer, ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    cantidad        = Column(Numeric(10, 3), nullable=False)  # S1-4b
    precio_unitario = Column(Numeric(10, 2), nullable=False)
    subtotal        = Column(Numeric(10, 2), nullable=False)
    __table_args__ = (
        CheckConstraint("cantidad > 0", name="venta_items_cantidad_check"),
    )

    venta           = relationship("Venta",    back_populates="items")
    producto        = relationship("Producto", back_populates="venta_items")

    @property
    def producto_nombre(self):
        return self.producto.nombre if self.producto else None
