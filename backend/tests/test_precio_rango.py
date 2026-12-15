"""S1-3e: rangos de precio y margen que usa el negocio real."""
from decimal import Decimal

from app.core.tenant import as_tenant, LEGACY_TENANT_ID
from app.models import Producto


def test_producto_precio_de_polleria_se_guarda(db):
    """El pollo a ~$3.500/kg entra: los precios son numeric(10,2)."""
    as_tenant(db, LEGACY_TENANT_ID)
    p = Producto(nombre="Pollo premium", precio=Decimal("3500.00"),
                 precio_costo=Decimal("2000.00"))
    db.add(p)
    db.commit()
    db.refresh(p)
    assert p.precio == Decimal("3500.00")


def test_precio_maximo_de_la_columna_se_guarda(db):
    as_tenant(db, LEGACY_TENANT_ID)
    p = Producto(nombre="Precio maximo", precio=Decimal("99999999.99"))
    db.add(p)
    db.commit()
    db.refresh(p)
    assert p.precio == Decimal("99999999.99")


def test_margen_individual_1000_se_guarda(db):
    """Bloqueante de S1-3e: con numeric(5,2) (max 999.99) esto desbordaba."""
    as_tenant(db, LEGACY_TENANT_ID)
    p = Producto(nombre="Margen tope", precio=Decimal("110.00"),
                 precio_costo=Decimal("10.00"), margen_individual=Decimal("1000.00"))
    db.add(p)
    db.commit()
    db.refresh(p)
    assert p.margen_individual == Decimal("1000.00")
