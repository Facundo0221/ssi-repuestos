# MotorRepuesto SSI

Sistema de gestión para tienda de repuestos de motos.

API FastAPI + PostgreSQL + frontend Nginx, todo en Docker Compose.
El esquema de la base lo gestiona **Alembic**; los seeds corren desde un
servicio one-shot (`migrate`) antes de que arranque el backend.

## Requisitos

- Docker + Docker Compose v2

## Arranque

### 1. Configurar variables de entorno

El proyecto usa **un único `.env` en la raíz**, que alimenta tanto a Docker Compose (credenciales de Postgres) como a los contenedores `backend` y `migrate` (`ROOT_PASSWORD`, `SECRET_KEY`, CORS).

```bash
cp .env.example .env
```
