"""
seed_demo.py — Datos de ejemplo del MotorRepuesto SSI.

Opcional. Se corre a mano para tener datos de prueba. Idempotente.

Uso:
    docker compose run --rm backend python -m app.seed_demo
"""
from app.database import SessionLocal
from app import models
from app.core.seeds import ensure_legacy_tenant
from app.core.tenant import as_tenant


CATEGORIAS = [
    ("Motor y Componentes", "Pistones, válvulas, juntas, aros", "engine"),
    ("Electricidad", "Baterías, sensores y sistema eléctrico", "bolt"),
    ("Transmisión y Embrague", "Kits, cadenas, discos", "gear"),
    ("Frenos, Suspensión y Dirección", "Pastillas, discos, amortiguadores", "brake"),
    ("Carburación, Inyección y Admisión", "Carburadores, filtros, cables", "fuel"),
    ("Filtros", "Filtros de aire, nafta y aceite", "filter"),
]

SUBCATEGORIAS = {
    "Motor y Componentes": ["Pistones", "Válvulas", "Juegos de juntas", "Aros", "Tapas de cilindro"],
    "Electricidad": ["Baterías", "Sensores"],
    "Transmisión y Embrague": ["Kit de transmisión", "Cadenas", "Discos de embrague"],
    "Frenos, Suspensión y Dirección": [
        "Pastillas y zapatas", "Discos de freno", "Amortiguadores",
        "Horquilla", "Barrales", "Rulemanes de dirección",
    ],
    "Carburación, Inyección y Admisión": [
        "Carburadores", "Cuerpo de mariposa", "Filtros de aire",
        "Múltiple de admisión", "Cables de acelerador",
    ],
    "Filtros": ["Filtro de aire", "Filtro de nafta", "Filtro de aceite"],
}

LOCALES = [
    ("Local 1", "Av. Principal 123"),
    ("Local 2", "Calle Secundaria 456"),
]

PRODUCTOS = [
    {
        "nombre": "Filtro de aire estándar 110/150",
        "descripcion": "Compatible 110cc y 150cc",
        "precio": 1500.00, "precio_costo": 900.00, "precio_oferta": 1200.00,
        "cat": "Filtros", "sub": "Filtro de aire",
        "moto_110": True, "moto_150": True, "moto_200": False,
        "marca": "Estándar", "stock_inicial": 10, "stock_minimo": 3,
        "codigo_barras": "7790001100001",
    },
    {
        "nombre": "Kit de pistón STD 150",
        "descripcion": "Kit completo pistón+aros",
        "precio": 4200.00, "precio_costo": 2500.00, "precio_oferta": None,
        "cat": "Motor y Componentes", "sub": "Pistones",
        "moto_110": False, "moto_150": True, "moto_200": False,
        "marca": "Premium", "stock_inicial": 5, "stock_minimo": 2,
        "codigo_barras": "7790001500001",
    },
    {
        "nombre": "Batería 12V 5Ah",
        "descripcion": "Batería sellada de larga duración",
        "precio": 8500.00, "precio_costo": 5000.00, "precio_oferta": None,
        "cat": "Electricidad", "sub": "Baterías",
        "moto_110": True, "moto_150": True, "moto_200": True,
        "marca": "Yuasa", "stock_inicial": 8, "stock_minimo": 2,
        "codigo_barras": "7790001200001",
    },
]


def seed_demo() -> None:
    """Datos de ejemplo dentro del tenant legacy (motorepuesto)."""
    db = SessionLocal()
    try:
        tenant = ensure_legacy_tenant(db)
        db.commit()
        as_tenant(db, tenant.id)

        for nombre, direccion in LOCALES:
            if not db.query(models.Local).filter(models.Local.nombre == nombre).first():
                db.add(models.Local(nombre=nombre, direccion=direccion))
        db.commit()

        for nombre, desc, icono in CATEGORIAS:
            cat = db.query(models.Categoria).filter(models.Categoria.nombre == nombre).first()
            if not cat:
                cat = models.Categoria(nombre=nombre, descripcion=desc, icono=icono)
                db.add(cat)
                db.flush()
            for sub_nombre in SUBCATEGORIAS[nombre]:
                exists = db.query(models.Subcategoria).filter(
                    models.Subcategoria.categoria_id == cat.id,
                    models.Subcategoria.nombre == sub_nombre,
                ).first()
                if not exists:
                    db.add(models.Subcategoria(categoria_id=cat.id, nombre=sub_nombre))
        db.commit()

        primer_local = db.query(models.Local).order_by(models.Local.id).first()
        for p in PRODUCTOS:
            if db.query(models.Producto).filter(
                models.Producto.codigo_barras == p["codigo_barras"]
            ).first():
                continue
            cat = db.query(models.Categoria).filter(models.Categoria.nombre == p["cat"]).first()
            sub = db.query(models.Subcategoria).filter(
                models.Subcategoria.categoria_id == cat.id,
                models.Subcategoria.nombre == p["sub"],
            ).first()
            prod = models.Producto(
                nombre=p["nombre"], descripcion=p["descripcion"],
                precio=p["precio"], precio_costo=p["precio_costo"],
                precio_oferta=p["precio_oferta"],
                subcategoria_id=sub.id,
                moto_110=p["moto_110"], moto_150=p["moto_150"], moto_200=p["moto_200"],
                marca=p["marca"], stock_minimo=p["stock_minimo"],
                codigo_barras=p["codigo_barras"],
                stock=p["stock_inicial"],
            )
            db.add(prod)
            db.flush()
            if primer_local:
                db.add(models.StockLocal(
                    producto_id=prod.id, local_id=primer_local.id,
                    cantidad=p["stock_inicial"],
                ))
        db.commit()
        print("✓ Datos demo cargados (locales, categorías, subcategorías, productos).")
    finally:
        db.close()


if __name__ == "__main__":
    seed_demo()
