"""
auth.py — Autenticación JWT para MotorRepuesto SSI
"""
import uuid
from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.database import get_db
from app import models
from app.core import models_platform
from app.core.tenant import as_tenant
import os

SECRET_KEY = os.getenv("SECRET_KEY")

if not SECRET_KEY or len(SECRET_KEY) < 32 or SECRET_KEY.startswith("cambia_esto"):
    raise RuntimeError(
        "SECRET_KEY no configurada o insegura (mínimo 32 caracteres, distinta del ejemplo). "
        "Generá una con: python3 -c \"import secrets; print(secrets.token_hex(32))\""
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("TOKEN_EXPIRE_MINUTES", "480"))  # 8h por defecto

pwd_context   = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


# ── Passwords ─────────────────────────────────────────────────────────────────
def hash_password(password: str) -> str:
    return pwd_context.hash(password)

def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# ── Tokens ────────────────────────────────────────────────────────────────────
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (
        expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


# ── Dependencias ──────────────────────────────────────────────────────────────
def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.Usuario:
    """
    Valida el JWT y deja el tenant fijado en la sesión (`as_tenant`): desde acá
    en adelante TODAS las consultas ORM de la request quedan filtradas por el
    tenant del token. El token debe traer `tid` (los emitidos antes de S1-3a no
    lo tienen y dejan de valer).
    """
    exc = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Token inválido o expirado",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload  = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username = payload.get("sub")
        tid      = payload.get("tid")
        if not username or not tid:
            raise exc
        tenant_id = uuid.UUID(str(tid))
    except (JWTError, ValueError):
        raise exc

    # `tenants` es tabla de plataforma: no está filtrada por tenant.
    tenant = db.get(models_platform.Tenant, tenant_id)
    if not tenant:
        raise exc
    if tenant.status != "active":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Negocio suspendido",
            headers={"WWW-Authenticate": "Bearer"},
        )

    as_tenant(db, tenant.id)
    user = db.query(models.Usuario).filter(
        models.Usuario.username == username,
        models.Usuario.activo   == True,
    ).first()
    if not user:
        raise exc
    # Versión de clave: un token sin `pv` (emitido antes de este cambio) vale 0.
    # Tras un cambio de clave la columna sube y los tokens anteriores caen.
    try:
        pv = int(payload.get("pv", 0))
    except (TypeError, ValueError):
        raise exc
    if pv != (user.password_version or 0):
        raise exc
    return user


def require_roles(*roles: str):
    """Dependencia para restringir por rol. root siempre pasa."""
    def checker(current_user: models.Usuario = Depends(get_current_user)):
        if current_user.rol not in roles and current_user.rol != "root":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Se requiere rol: {', '.join(roles)}",
            )
        return current_user
    return checker


# Atajos
require_root    = require_roles("root")
require_gerente = require_roles("root", "gerente")
require_any     = get_current_user
