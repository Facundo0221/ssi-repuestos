"""
main.py — Servidor principal MotorRepuesto SSI

El esquema lo gestiona Alembic (migrations/) y los seeds corren desde
el servicio `migrate` del compose. Este archivo solo declara la app.
"""
import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.routers import auth, usuarios, locales, categorias, productos, ventas, importar
from app.routers import config as tenant_config_router

STATIC_DIR = os.getenv(
    "STATIC_DIR",
    str(Path(__file__).resolve().parent.parent / "static" / "imagenes"),
)
STATIC_BASE = os.getenv(
    "STATIC_BASE",
    str(Path(__file__).resolve().parent.parent / "static"),
)
os.makedirs(STATIC_DIR, exist_ok=True)


_raw_origins = os.getenv("ALLOWED_ORIGINS", "")
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app = FastAPI(
    title="MotorRepuesto SSI",
    description="API de gestión para tienda de repuestos de motos — v0.6",
    version="0.6.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

app.mount("/static", StaticFiles(directory=STATIC_BASE), name="static")

app.include_router(auth.router)
app.include_router(usuarios.router)
app.include_router(locales.router)
app.include_router(categorias.router)
app.include_router(productos.router)
app.include_router(ventas.router)
app.include_router(importar.router)
app.include_router(tenant_config_router.router)


@app.get("/", tags=["Root"])
def root():
    return {"api": "MotorRepuesto SSI v0.6", "docs": "/docs"}
