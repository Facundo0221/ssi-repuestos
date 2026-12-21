from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app import models, schemas
from app.auth import require_gerente, get_current_user
from app.core.modules import require_module

router = APIRouter(
    prefix="/categorias",
    tags=["Categorías"],
    dependencies=[Depends(require_module("catalogo"))],
)


@router.get("/", response_model=list[schemas.CategoriaOut])
def listar_categorias(
    db: Session = Depends(get_db),
    _: models.Usuario = Depends(get_current_user),
):
    return db.query(models.Categoria).all()


@router.get("/{categoria_id}/subcategorias", response_model=list[schemas.SubcategoriaOut])
def listar_subcategorias(
    categoria_id: int,
    db: Session = Depends(get_db),
    _: models.Usuario = Depends(get_current_user),
):
    categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    return categoria.subcategorias


@router.post("/", response_model=schemas.CategoriaOut, status_code=201)
def crear_categoria(
    data: schemas.CategoriaCreate,
    db: Session = Depends(get_db),
    _=Depends(require_gerente),
):
    nueva = models.Categoria(**data.model_dump())
    db.add(nueva)
    db.commit()
    db.refresh(nueva)
    return nueva


@router.post("/subcategorias", response_model=schemas.SubcategoriaOut, status_code=201)
def crear_subcategoria(
    data: schemas.SubcategoriaCreate,
    db: Session = Depends(get_db),
    _=Depends(require_gerente),
):
    nueva = models.Subcategoria(**data.model_dump())
    db.add(nueva)
    db.commit()
    db.refresh(nueva)
    return nueva


def _productos_de_subcategorias(db: Session, subcategoria_ids: list[int]) -> int:
    """Cuenta productos activos E inactivos: el SET NULL los dejaria sin clasificar."""
    if not subcategoria_ids:
        return 0
    return db.query(models.Producto).filter(
        models.Producto.subcategoria_id.in_(subcategoria_ids)
    ).count()


@router.patch("/{categoria_id}", response_model=schemas.CategoriaOut)
def actualizar_categoria(
    categoria_id: int,
    data: schemas.CategoriaUpdate,
    db: Session = Depends(get_db),
    _=Depends(require_gerente),
):
    categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    cambios = data.model_dump(exclude_unset=True)
    if "nombre" in cambios and cambios["nombre"] is None:
        raise HTTPException(status_code=422, detail="nombre no puede ser null")
    for campo, valor in cambios.items():
        setattr(categoria, campo, valor)
    db.commit()
    db.refresh(categoria)
    return categoria


@router.delete("/{categoria_id}", status_code=204)
def eliminar_categoria(
    categoria_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_gerente),
):
    categoria = db.query(models.Categoria).filter(models.Categoria.id == categoria_id).first()
    if not categoria:
        raise HTTPException(status_code=404, detail="Categoría no encontrada")
    usados = _productos_de_subcategorias(db, [s.id for s in categoria.subcategorias])
    if usados:
        raise HTTPException(
            status_code=400,
            detail=f"No se puede eliminar: tiene {usados} producto(s), incluidos los desactivados",
        )
    db.delete(categoria)
    db.commit()


@router.patch("/subcategorias/{subcategoria_id}", response_model=schemas.SubcategoriaOut)
def actualizar_subcategoria(
    subcategoria_id: int,
    data: schemas.SubcategoriaUpdate,
    db: Session = Depends(get_db),
    _=Depends(require_gerente),
):
    sub = db.query(models.Subcategoria).filter(models.Subcategoria.id == subcategoria_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Subcategoría no encontrada")
    cambios = data.model_dump(exclude_unset=True)
    if "nombre" in cambios and cambios["nombre"] is None:
        raise HTTPException(status_code=422, detail="nombre no puede ser null")
    for campo, valor in cambios.items():
        setattr(sub, campo, valor)
    db.commit()
    db.refresh(sub)
    return sub


@router.delete("/subcategorias/{subcategoria_id}", status_code=204)
def eliminar_subcategoria(
    subcategoria_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_gerente),
):
    sub = db.query(models.Subcategoria).filter(models.Subcategoria.id == subcategoria_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Subcategoría no encontrada")
    usados = _productos_de_subcategorias(db, [sub.id])
    if usados:
        raise HTTPException(
            status_code=400,
            detail=f"No se puede eliminar: tiene {usados} producto(s), incluidos los desactivados",
        )
    db.delete(sub)
    db.commit()
