# MotorRepuesto SSI

Sistema de gestión para tienda de repuestos de motos.

API FastAPI + PostgreSQL + frontend Nginx, todo en Docker Compose.

## Requisitos

- Docker + Docker Compose v2

## Arranque

### 1. Configurar variables de entorno

El proyecto usa **un único `.env` en la raíz**, que alimenta tanto a Docker Compose (credenciales de Postgres) como al contenedor backend (`ROOT_PASSWORD`, `SECRET_KEY`, CORS).

```bash
cp .env.example .env
```
