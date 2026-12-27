"""
schemas.py — Schemas Pydantic para MotorRepuesto SSI

Separamos esquemas INTERNOS (con precio_costo) de PÚBLICOS (sin él)
para no exponer márgenes al catálogo público.
"""
from pydantic import BaseModel, field_validator, Field
from decimal import Decimal
from typing import Optional, List
from datetime import datetime, date
from ._sanitize import limpiar_texto, limpiar_url

# ── CATEGORÍAS ────────────────────────────────────────────────────────────────
class CategoriaBase(BaseModel):
    nombre: str
    descripcion: Optional[str] = None
    icono: Optional[str] = None

def _nombre_no_vacio(v):
    v = limpiar_texto(v)
    if not v:
        raise ValueError("El nombre no puede estar vacío")
    return v


class CategoriaCreate(CategoriaBase):
    @field_validator("nombre")
    @classmethod
    def nombre_valido(cls, v):
        return _nombre_no_vacio(v)


class CategoriaUpdate(BaseModel):
    """PATCH: todos opcionales."""
    nombre: Optional[str] = None
    descripcion: Optional[str] = None
    icono: Optional[str] = None

    @field_validator("nombre")
    @classmethod
    def nombre_valido(cls, v):
        return None if v is None else _nombre_no_vacio(v)

class CategoriaOut(CategoriaBase):
    id: int
    creado_en: datetime
    model_config = {"from_attributes": True}

# ── SUBCATEGORÍAS ─────────────────────────────────────────────────────────────
class SubcategoriaBase(BaseModel):
    nombre: str
    categoria_id: int

class SubcategoriaCreate(SubcategoriaBase):
    @field_validator("nombre")
    @classmethod
    def nombre_valido(cls, v):
        return _nombre_no_vacio(v)


class SubcategoriaUpdate(BaseModel):
    nombre: Optional[str] = None

    @field_validator("nombre")
    @classmethod
    def nombre_valido(cls, v):
        return None if v is None else _nombre_no_vacio(v)

class SubcategoriaOut(SubcategoriaBase):
    id: int
    creado_en: datetime
    model_config = {"from_attributes": True}

# ── STOCK POR LOCAL ───────────────────────────────────────────────────────────
class StockLocalOut(BaseModel):
    local_id: int
    cantidad: Decimal  # S1-4b
    model_config = {"from_attributes": True}

# ── PRODUCTOS ─────────────────────────────────────────────────────────────────
class ProductoBase(BaseModel):
    nombre: str
    descripcion: Optional[str] = None
    precio: Decimal
    precio_oferta: Optional[Decimal] = None
    unidad: str = "unidad"  # S1-4b
    imagen_url: Optional[str] = None
    subcategoria_id: Optional[int] = None
    moto_110: bool = False
    moto_150: bool = False
    moto_200: bool = False
    marca: Optional[str] = None
    medida: Optional[str] = None
    codigo_barras: Optional[str] = None
    stock: float = 0
    stock_minimo: float = 0
    activo: bool = True

class ProductoCreate(ProductoBase):
    """Para crear un producto desde el panel (incluye precio_costo y margen)."""
    precio_costo: Optional[Decimal] = None
    margen_individual: Optional[Decimal] = None

    @field_validator("nombre", "descripcion", "marca", "medida", "codigo_barras")
    @classmethod
    def validar_textos(cls, v):
        return limpiar_texto(v)

    @field_validator("precio", "precio_costo", "precio_oferta", "stock_minimo")
    @classmethod
    def validar_no_negativos(cls, v):
        if v is not None and v < 0:
            raise ValueError("No puede ser negativo")
        return v

    @field_validator("codigo_barras")
    @classmethod
    def codigo_vacio_a_none(cls, v):
        return v or None

    @field_validator("imagen_url")
    @classmethod
    def validar_url(cls, v):
        return limpiar_url(v)

class ProductoUpdate(BaseModel):
    """Para PATCH — todos opcionales. margen_individual=0 borra el margen."""
    nombre: Optional[str] = None
    descripcion: Optional[str] = None
    precio: Optional[Decimal] = None
    precio_costo: Optional[Decimal] = None  # costo de compra base
    precio_oferta: Optional[Decimal] = None
    margen_individual: Optional[Decimal] = None  # None=no tocó, 0=borrar, N=activo
    imagen_url: Optional[str] = None
    subcategoria_id: Optional[int] = None
    unidad: Optional[str] = None  # S1-4b
    moto_110: Optional[bool] = None
    moto_150: Optional[bool] = None
    moto_200: Optional[bool] = None
    marca: Optional[str] = None
    medida: Optional[str] = None
    codigo_barras: Optional[str] = None
    stock: Optional[float] = None
    stock_minimo: Optional[float] = None
    activo: Optional[bool] = None
    #sanitize
    @field_validator("nombre", "descripcion", "marca", "medida", "codigo_barras")
    @classmethod
    def validar_textos(cls, v):
        return limpiar_texto(v)

    @field_validator("precio", "precio_costo", "precio_oferta", "stock_minimo")
    @classmethod
    def validar_no_negativos(cls, v):
        if v is not None and v < 0:
            raise ValueError("No puede ser negativo")
        return v

    @field_validator("codigo_barras")
    @classmethod
    def codigo_vacio_a_none(cls, v):
        return v or None

    @field_validator("imagen_url")
    @classmethod
    def validar_url(cls, v):
        return limpiar_url(v)

class ProductoOut(ProductoBase):
    """Respuesta completa — incluye precio_costo y margen (solo para usuarios autenticados)."""
    id: int
    precio_costo: Optional[Decimal] = None
    margen_individual: Optional[Decimal] = None
    # FIX #3: stock_local expuesto cuando se filtra por local
    stock_local: Optional[Decimal] = None  # S1-4b
    creado_en: datetime
    actualizado_en: datetime
    model_config = {"from_attributes": True}

class ProductoPublico(ProductoBase):
    """Versión pública — NO incluye precio_costo ni margen."""
    id: int
    model_config = {"from_attributes": True}

class ProductoMinimo(BaseModel):
    """Versión compacta para listas, ventas y búsquedas (autenticado)."""
    id: int
    nombre: str
    precio: Decimal
    precio_costo: Optional[Decimal] = None
    precio_oferta: Optional[Decimal] = None
    margen_individual: Optional[Decimal] = None
    stock: float
    # FIX #3: stock_local expuesto cuando se filtra por local
    stock_local: Optional[float] = None
    marca: Optional[str] = None
    medida: Optional[str] = None
    codigo_barras: Optional[str] = None
    imagen_url: Optional[str] = None
    model_config = {"from_attributes": True}

# ── PRECIO HISTORIAL ──────────────────────────────────────────────────────────
class PrecioHistorialOut(BaseModel):
    id: int
    producto_id: int
    precio_anterior: Decimal
    precio_nuevo: Decimal
    usuario_id: Optional[int] = None
    creado_en: datetime
    model_config = {"from_attributes": True}

# ── AJUSTE DE STOCK ───────────────────────────────────────────────────────────
class AjusteStockCreate(BaseModel):
    cantidad: Decimal  # S1-4b: positivo=entrada, negativo=salida
    motivo: Optional[str] = None
    local_id: Optional[int] = None

class AjusteStockOut(BaseModel):
    id: int
    producto_id: int
    local_id: Optional[int] = None
    cantidad: Decimal  # S1-4b
    stock_antes: Decimal
    stock_despues: Decimal
    motivo: Optional[str] = None
    creado_en: datetime
    model_config = {"from_attributes": True}

# ── LOCALES ───────────────────────────────────────────────────────────────────
class LocalOut(BaseModel):
    id: int
    nombre: str
    direccion: Optional[str] = None
    activo: bool
    model_config = {"from_attributes": True}

# ── USUARIOS ──────────────────────────────────────────────────────────────────
MIN_PASSWORD = 8


def validar_password_nueva(v: str) -> str:
    if len(v) < MIN_PASSWORD:
        raise ValueError(f"la contraseña debe tener al menos {MIN_PASSWORD} caracteres")
    if len(v.encode("utf-8")) > 72:  # límite de bcrypt
        raise ValueError("la contraseña no puede superar los 72 bytes")
    return v


class UsuarioCreate(BaseModel):
    username: str
    password: str
    nombre_real: Optional[str] = None
    rol: str = "vendedor"
    local_id: Optional[int] = None

    @field_validator("rol")
    @classmethod
    def validate_rol(cls, v):
        if v not in ("root", "gerente", "vendedor"):
            raise ValueError("rol debe ser: root, gerente o vendedor")
        return v

    #sanitize
    @field_validator("username", "nombre_real")
    @classmethod
    def validar_textos(cls, v):
        return limpiar_texto(v)

    @field_validator("password")
    @classmethod
    def validar_password(cls, v):
        return validar_password_nueva(v)

    @field_validator("username")
    @classmethod
    def validar_username(cls, v):
        # Solo letras, números, punto, guion y guion bajo
        if not v.replace(".", "").replace("-", "").replace("_", "").isalnum():
            raise ValueError("username solo admite letras, números, '.', '-' y '_'")
        return v

class UsuarioUpdate(BaseModel):
    nombre_real: Optional[str] = None
    rol: Optional[str] = None
    local_id: Optional[int] = None
    activo: Optional[bool] = None
    password: Optional[str] = None

    @field_validator("password")
    @classmethod
    def validar_password(cls, v):
        return v if v is None else validar_password_nueva(v)

    #sanitize
    @field_validator("rol")
    @classmethod
    def validate_rol(cls, v):
        if v is None:
            return v  # no lo tocó, está bien
        if v not in ("root", "gerente", "vendedor"):
            raise ValueError("rol debe ser: root, gerente o vendedor")
        return v

    @field_validator("nombre_real")
    @classmethod
    def validar_nombre(cls, v):
        return limpiar_texto(v)

class ChangePasswordRequest(BaseModel):
    password_actual: str
    password_nueva: str

    @field_validator("password_nueva")
    @classmethod
    def validar_nueva(cls, v):
        return validar_password_nueva(v)


class UsuarioOut(BaseModel):
    id: int
    username: str
    nombre_real: Optional[str] = None
    rol: str
    local_id: Optional[int] = None
    activo: bool
    creado_en: datetime
    model_config = {"from_attributes": True}

# ── AUTH ──────────────────────────────────────────────────────────────────────
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    usuario: UsuarioOut

# ── VENTAS ────────────────────────────────────────────────────────────────────
# Medios de pago admitidos. Agregar uno es un cambio de codigo, no una migracion (sin CHECK en la base).
MEDIOS_PAGO = ("efectivo", "transferencia", "debito", "credito", "qr")


class VentaItemCreate(BaseModel):
    producto_id: int
    cantidad: Decimal = Field(gt=0, max_digits=10, decimal_places=3)  # S1-4b

class VentaItemOut(BaseModel):
    id: int
    producto_id: int
    cantidad: Decimal  # S1-4b
    precio_unitario: Decimal
    subtotal: Decimal
    producto_nombre: Optional[str] = None
    model_config = {"from_attributes": True}

class VentaCreate(BaseModel):
    items: List[VentaItemCreate]
    notas: Optional[str] = None
    medio_pago: Optional[str] = None
    # sanitize
    @field_validator("notas")
    @classmethod
    def validar_notas(cls, v):
        return limpiar_texto(v)

    @field_validator("medio_pago")
    @classmethod
    def validar_medio_pago(cls, v):
        if v is None:
            return None
        v = v.strip().lower()
        if v == "":
            return None
        if v not in MEDIOS_PAGO:
            raise ValueError("Medio de pago inválido. Opciones: " + ", ".join(MEDIOS_PAGO))
        return v


class VentaAnular(BaseModel):
    motivo: Optional[str] = None
    #sanitize
    @field_validator("motivo")
    @classmethod
    def validar_motivo(cls, v):
        return limpiar_texto(v)

class VentaOut(BaseModel):
    id: int
    local_id: int
    usuario_id: Optional[int] = None
    local_nombre: Optional[str] = None
    vendedor_nombre: Optional[str] = None
    total: Decimal
    notas: Optional[str] = None
    medio_pago: Optional[str] = None
    anulada: bool = False
    anulada_motivo: Optional[str] = None
    anulada_en: Optional[datetime] = None
    creado_en: datetime
    items: List[VentaItemOut] = []
    model_config = {"from_attributes": True}

# ── ESTADÍSTICAS ──────────────────────────────────────────────────────────────
class StatsLocal(BaseModel):
    local_id: int
    local_nombre: str
    total_ventas: int
    monto_total: Decimal
    productos_vendidos: int

class StatsGenerales(BaseModel):
    total_productos: int
    productos_sin_stock: int
    productos_stock_bajo: int
    total_ventas_hoy: int
    monto_ventas_hoy: Decimal
    por_local: List[StatsLocal]

# ── PANEL (dashboard) ─────────────────────────────────────────────────────────
class PanelHoy(BaseModel):
    total: Decimal
    tickets: int
    promedio: Decimal

class PanelDia(BaseModel):
    fecha: date
    total: Decimal
    tickets: int

class PanelReciente(BaseModel):
    id: int
    fecha: date
    hora: str  # "HH:MM", hora de Buenos Aires
    local_id: int
    local_nombre: Optional[str] = None
    vendedor_id: Optional[int] = None
    vendedor_nombre: Optional[str] = None
    total: Decimal
    anulada: bool = False

class PanelVentas(BaseModel):
    hoy: PanelHoy
    serie_7_dias: List[PanelDia]
    recientes: List[PanelReciente]

class CierreVendedor(BaseModel):
    usuario_id: Optional[int]
    username: Optional[str]
    nombre_real: Optional[str]
    cantidad_ventas: int
    monto_total: Decimal

class CierreMedioPago(BaseModel):
    medio_pago: str  # 'sin_especificar' agrupa las ventas sin medio (anteriores o del POS viejo)
    cantidad_ventas: int
    monto_total: Decimal

class CierreCaja(BaseModel):
    fecha: date
    local_id: int
    local_nombre: str
    total_ventas: int
    monto_total: Decimal
    ventas_anuladas: int
    por_vendedor: List[CierreVendedor]
    por_medio_pago: List[CierreMedioPago] = []

# ── FINANZAS (lógica movida desde frontend) ───────────────────────────────────
class VentaMensual(BaseModel):
    mes: str  # "2026-01"
    total_ventas: int
    monto_total: Decimal
    ganancia_bruta: Decimal

class ProductoTopVentas(BaseModel):
    producto_id: int
    nombre: str
    cantidad_vendida: float
    monto_total: Decimal
    ganancia_bruta: Decimal

class ReporteFinanciero(BaseModel):
    fecha_desde: date
    fecha_hasta: date
    monto_ventas: Decimal
    costo_total: Decimal
    ganancia_bruta: Decimal
    margen_promedio_pct: Decimal
    cantidad_ventas: int
    por_mes: List[VentaMensual]
    top_productos: List[ProductoTopVentas]
