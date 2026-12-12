from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.database import get_db
from app import models, schemas
from app.auth import get_current_user
from app.core.modules import require_module

router = APIRouter(
    prefix="/locales",
    tags=["Locales"],
    dependencies=[Depends(require_module("locales"))],
)


@router.get("/", response_model=list[schemas.LocalOut])
def listar_locales(
    db: Session = Depends(get_db),
    _: models.Usuario = Depends(get_current_user),
):
    return db.query(models.Local).filter(models.Local.activo == True).all()
