from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Form, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from app.database import get_db
from app import models, schemas
from app.auth import hash_password, verify_password, create_access_token, get_current_user
from app.core import models_platform
from app.core.tenant import as_tenant

router = APIRouter(prefix="/auth", tags=["Autenticación"])

# Hash de relleno: si el negocio o el usuario no existen igual gastamos un
# bcrypt, así el tiempo de respuesta no revela qué códigos de negocio existen.
_DUMMY_HASH = hash_password("relleno-para-igualar-tiempos")


def _credenciales_invalidas() -> HTTPException:
    # Mismo mensaje para negocio inexistente, usuario inexistente o contraseña
    # incorrecta: no se puede enumerar negocios ni usuarios.
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Negocio, usuario o contraseña incorrectos",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _token_de(user: models.Usuario) -> str:
    return create_access_token({
        "sub": user.username,
        "tid": str(user.tenant_id),
        "rol": user.rol,
        "local_id": user.local_id,
        "pv": user.password_version or 0,
    })


@router.post("/login", response_model=schemas.Token)
def login(
    form_data: OAuth2PasswordRequestForm = Depends(),
    negocio: str = Form(..., description="Código de negocio (slug del tenant)"),
    db: Session = Depends(get_db),
):
    # 1) Resolver el tenant por slug. `tenants` es tabla de plataforma (sin filtro).
    tenant = db.query(models_platform.Tenant).filter(
        models_platform.Tenant.slug == negocio.strip().lower()
    ).first()

    if not tenant:
        verify_password(form_data.password, _DUMMY_HASH)
        raise _credenciales_invalidas()

    # 2) Fijar el tenant en la sesión ANTES de buscar al usuario: sin esto la
    #    falla cerrada impide consultar `usuarios`, y con él la búsqueda
    #    queda limitada a los usuarios de ese tenant.
    as_tenant(db, tenant.id)

    user = db.query(models.Usuario).filter(
        models.Usuario.username == form_data.username,
        models.Usuario.activo == True
    ).first()

    if not user:
        verify_password(form_data.password, _DUMMY_HASH)
        raise _credenciales_invalidas()
    if not verify_password(form_data.password, user.password_hash):
        raise _credenciales_invalidas()

    # 3) Credenciales válidas pero negocio suspendido: recién acá se avisa
    #    (solo lo ve quien ya demostró ser usuario del negocio).
    if tenant.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Negocio suspendido. Contactá a tu proveedor.",
        )

    return {"access_token": _token_de(user), "token_type": "bearer", "usuario": user}


@router.get("/me", response_model=schemas.UsuarioOut)
def me(current_user: models.Usuario = Depends(get_current_user)):
    return current_user


@router.post("/change-password", response_model=schemas.Token)
def change_password(
    data: schemas.ChangePasswordRequest,
    db: Session = Depends(get_db),
    current_user: models.Usuario = Depends(get_current_user),
):
    # 400 (no 401): el frontend cierra sesión ante cualquier 401.
    if not verify_password(data.password_actual, current_user.password_hash):
        raise HTTPException(status_code=400, detail="La contraseña actual es incorrecta")
    if data.password_nueva == data.password_actual:
        raise HTTPException(status_code=400, detail="La contraseña nueva debe ser distinta de la actual")

    current_user.password_hash = hash_password(data.password_nueva)
    current_user.password_version = (current_user.password_version or 0) + 1
    current_user.password_changed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(current_user)
    # Token nuevo con el `pv` nuevo: quien cambia su clave conserva la sesión,
    # todas las demás (tokens con el `pv` viejo) caen.
    return {"access_token": _token_de(current_user), "token_type": "bearer", "usuario": current_user}
