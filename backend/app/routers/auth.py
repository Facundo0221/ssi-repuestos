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

    token = create_access_token({
        "sub": user.username,
        "tid": str(tenant.id),
        "rol": user.rol,
        "local_id": user.local_id,
    })
    return {"access_token": token, "token_type": "bearer", "usuario": user}


@router.get("/me", response_model=schemas.UsuarioOut)
def me(current_user: models.Usuario = Depends(get_current_user)):
    return current_user
