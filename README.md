MotorRepuesto SSI

Sistema de gestión para tienda de repuestos de motos.

API FastAPI + PostgreSQL + frontend Nginx, todo en Docker Compose.
El esquema lo gestiona Alembic; los seeds corren desde un servicio
one-shot (migrate) antes de que arranque el backend.
Requisitos

    Docker + Docker Compose v2

Arranque
1. Configurar variables de entorno

El proyecto usa un único .env en la raíz, que alimenta tanto a Docker Compose (credenciales de Postgres) como a los contenedores backend y migrate (ROOT_PASSWORD, SECRET_KEY, CORS).

cp .env.example .env

Editá .env y reemplazá todos los valores cambia_esto_por_....
2. Generar los secretos

SECRET_KEY (firma de JWT):

python3 -c "import secrets; print(secrets.token_urlsafe(64))"

POSTGRES_PASSWORD y ROOT_PASSWORD: el mismo comando sirve. Usá cadenas largas y únicas, distintas entre sí.

    ⚠️ Si ya tenías una base creada con una password anterior, Postgres no aplica POSTGRES_PASSWORD sobre un volumen existente. Para empezar limpio:

    docker compose down -v

    Eso borra todos los datos. Si querés conservarlos, cambiá la password dentro de Postgres con ALTER USER postgres PASSWORD '...';.

3. Levantar

docker compose up -d --build

Orden de arranque:

db (healthy) → migrate (corre alembic + seed y termina) → backend (healthy) → frontend

    Frontend: http://localhost

    API (Swagger): http://localhost/api/docs (según config de nginx)

    Postgres: localhost:5432 (solo dentro de la red interna)

Si migrate falla, el backend no arranca. Revisá:

docker compose logs migrate
4. Verificar que el seed creó el root

docker compose logs migrate | grep -i root

Debe aparecer:

    ✓ Usuario root creado (password desde ROOT_PASSWORD env) — primera vez

    ✓ Usuario root ya existe. — arranques posteriores

Iniciá sesión con usuario root y la contraseña de ROOT_PASSWORD.
Servicios
Servicio	Propósito	Ciclo de vida
db	Postgres 16	restart: unless-stopped
migrate	Alembic + seed	One-shot, restart: "no", exit 0
backend	FastAPI (2 workers)	restart: unless-stopped
frontend	Nginx	restart: unless-stopped

backend depende de migrate con condition: service_completed_successfully. Si migrate falla, backend no arranca.
Migraciones (Alembic)

El esquema vive en backend/migrations/versions/. La migración inicial (d5e4659cae45_baseline.py) crea las 10 tablas y los 3 CHECK constraints.
Ver la revisión actual

docker compose run --rm migrate alembic current
Aplicar todas las migraciones pendientes

docker compose run --rm migrate alembic upgrade head
Revertir TODO (deja solo alembic_version) — ⚠️ BORRA TODOS LOS DATOS

docker compose run --rm migrate alembic downgrade base
Crear una nueva migración tras cambiar models.py
(requiere que la DB esté en head: correr upgrade head antes)

docker compose run --rm migrate alembic revision --autogenerate -m "descripcion"
Verificar que models.py y la DB están alineados

docker compose run --rm migrate python -m scripts.check_schema

Regla: cada cambio en backend/app/models.py requiere una migración nueva. Si no, check_schema.py falla y alembic upgrade head en una DB limpia no va a reflejar el modelo.

    ⚠️ alembic downgrade base es destructivo: borra las 10 tablas y deja solo alembic_version. Después hay que correr upgrade head + python -m app.seed para volver al estado funcional.

Seeds
Archivo	Qué hace	Cuándo corre
backend/app/seed.py	Crea el usuario root si no existe	Automático en migrate
backend/app/seed_demo.py	Datos de ejemplo (2 locales, 6 categorías, 3 productos)	Manual, opcional
Correr el seed de producción a mano

docker compose run --rm migrate python -m app.seed
Correr el seed de demo

docker compose run --rm migrate python -m app.seed_demo

Ambos son idempotentes.
Variables de entorno

Todas viven en .env (raíz). El archivo .env.example documenta cada una.
Variable	Obligatoria	Uso
POSTGRES_USER	Sí	Usuario de Postgres
POSTGRES_PASSWORD	Sí	Contraseña de Postgres
POSTGRES_DB	Sí	Nombre de la base
ROOT_PASSWORD	Sí	Contraseña del root creado por el seed (mín. 10 chars, no cambia_esto*)
SECRET_KEY	Sí	Firma de JWT (mín. 32 chars, no cambia_esto*)
TOKEN_EXPIRE_MINUTES	No	Minutos de validez del token (default 300)
ALLOWED_ORIGINS	No	Orígenes CORS separados por coma

Si falta una obligatoria, docker compose aborta con Falta POSTGRES_PASSWORD en .env de la raíz, o el contenedor migrate/backend falla con RuntimeError. No hay valores por defecto inseguros (nada de root1234 ni postgres:postgres).
Tests

Los tests corren en Docker contra una base aislada (motorespuesto_test). El conftest.py se niega a correr si la base no termina en _test, para no borrar la base de desarrollo.
Correr todos los tests

docker compose -f docker-compose.test.yml run --rm tests
Correr un test específico

docker compose -f docker-compose.test.yml run --rm tests pytest tests/test_ventas.py -v
Correr con coverage

docker compose -f docker-compose.test.yml run --rm tests pytest --cov=app --cov-report=term-missing
Lint (ruff, solo errores reales)

ruff está configurado con solo 3 reglas: F821 (undefined name — habría atrapado el bug del IntegrityError de S0-2), F811 (redefinition), E9 (syntax). No impone estilo.

docker compose run --rm -v $(pwd)/backend:/app backend sh -c "
pip install -q -r requirements-dev.txt && ruff check app/
"
CI

GitHub Actions corre ruff + alembic upgrade head + pytest en cada push a main y en cada PR. Ver .github/workflows/ci.yml.
Suite actual (21 tests)
Archivo	Tests	Qué cubre
test_config.py	8	Guards de ROOT_PASSWORD, SECRET_KEY, DATABASE_URL (S0-1b)
test_acceso.py	7	401 sin token, 200 con token, token inválido (S0-2)
test_margen.py	1	precio_historial.usuario_id = usuario real, no 1 hardcodeado (S0-2)
test_ventas.py	3	Venta descuenta stock, anular repone, stock insuficiente → 400 (S0-4.5)
test_schema.py	2	models.py alineado con DB, Alembic en head (S0-3)
Seguridad

    .env está en .gitignore; nunca commitearlo.

    ROOT_PASSWORD y SECRET_KEY no tienen fallback: si faltan o son débiles, el arranque falla con RuntimeError. Así no puede aparecer un root/root1234 en producción.

    SECRET_KEY debe ser única por despliegue. Si se filtra, rotarla invalida todas las sesiones (los usuarios deben re-loguearse).

    Si alguna vez un .env con secretos reales llegó al repo, rotá las credenciales: el historial de Git conserva los valores viejos aunque borres el archivo.

Estructura

.
├── .env.example # plantilla de variables (SÍ se versiona)
├── .gitignore
├── docker-compose.yml
├── docker-compose.test.yml # tests aislados (DB en tmpfs)
├── README.md
├── .github/
│ └── workflows/
│ └── ci.yml # GitHub Actions: ruff + alembic + pytest
├── backend/
│ ├── Dockerfile
│ ├── requirements.txt
│ ├── requirements-dev.txt # pytest, ruff, httpx
│ ├── pyproject.toml # config pytest + ruff
│ ├── alembic.ini
│ ├── migrations/
│ │ ├── env.py
│ │ ├── script.py.mako
│ │ └── versions/
│ │ └── d5e4659cae45_baseline.py
│ ├── scripts/
│ │ └── check_schema.py
│ ├── tests/
│ │ ├── conftest.py # guard _test + fixtures
│ │ ├── test_config.py # 8 tests
│ │ ├── test_acceso.py # 7 tests
│ │ ├── test_margen.py # 1 test
│ │ ├── test_ventas.py # 3 tests
│ │ └── test_schema.py # 2 tests
│ └── app/
│ ├── main.py # solo declara la app
│ ├── seed.py # seed de producción (root)
│ ├── seed_demo.py # seed de datos de ejemplo
│ ├── auth.py
│ ├── database.py
│ ├── models.py
│ ├── schemas.py
│ └── routers/
└── frontend/
├── dockerfile
├── nginx.conf
└── dashboard4.html
Comandos útiles
Ver logs del backend

docker compose logs -f backend
Ver logs del migrate (última corrida)

docker compose logs migrate
Entrar a Postgres

docker compose exec db psql -U postgres -d motorespuesto
Rebuild tras cambios en backend

docker compose up -d --build backend
Bajar todo (sin borrar la DB)

docker compose down
Bajar TODO y borrar la DB (la próxima vez migrate la recrea)

docker compose down -v
Correr migrate a mano (sin reiniciar backend)

docker compose run --rm migrate alembic upgrade head
docker compose run --rm migrate python -m app.seed
Problemas conocidos

    El primer docker compose up puede tardar ~60s (build + DB healthy + migrate + backend healthy).

    Si migrate queda en Exited (1), el backend no arranca. Ver docker compose logs migrate.

    alembic revision --autogenerate falla con Target database is not up to date si la DB no está en head. Solución: upgrade head antes.

    Los tests usan TestClient(app) directo, sin nginx. Los paths van sin el prefijo /api/ (ej. /auth/login, no /api/auth/login). Si se testea contra http://localhost (con nginx), sí lleva /api/.

    SQLAlchemy 2.0.23 (el que fija requirements.txt) no arranca en Python 3.13. No subir la versión de Python de la imagen sin actualizar SQLAlchemy.


## Plataforma (multi-tenant)

A partir de S1-1, el backend tiene una capa de plataforma separada de las tablas de negocio:

- `backend/app/core/models_platform.py` — `tenants`, `templates`, `modules`, `template_modules`, `tenant_modules`, `platform_users`
- `backend/app/core/catalog.py` — 20 módulos (12 disponibles, 8 próximamente) + 3 plantillas (Repuestos, Venta de productos, Genérica)
- `backend/app/core/seeds.py` — carga idempotente del catálogo (corre desde `migrate`)

**Estado actual:** las tablas de plataforma existen y el catálogo está cargado, pero las tablas de negocio (`productos`, `ventas`, etc.) todavía **no** tienen `tenant_id`. Eso llega en S1-2.

**Aislamiento:** por ahora es a nivel aplicación. RLS (Row-Level Security) llega en Sprint 2.

### Aislamiento por tenant (S1-2)

A partir de S1-2, las 10 tablas de negocio tienen `tenant_id` (UUID NOT NULL, FK a `tenants.id`).

**Estado actual:** la columna existe y los datos existentes están en el tenant legacy `motorepuesto` (UUID fijo `00000000-0000-4000-8000-000000000001`). **El filtro automático por tenant, el login por slug y el JWT con `tid` llegan en S1-3.** Mientras tanto:

- `tenant_id` tiene un `server_default` puente que apunta al legacy. Cualquier INSERT sin `tenant_id` explícito cae en el legacy.
- **No dar de alta un segundo tenant real hasta S1-3.** El aislamiento no está aplicado todavía: una fila de un tenant puede referenciar datos de otro (por ejemplo, un producto con un local ajeno).
- `usuarios.username` y `productos.codigo_barras` son únicos **por tenant**, no globales.
- RLS llega en Sprint 2.

En S1-3 se quita el `server_default` puente, se agrega el filtro automático (with_loader_criteria o similar) y el login pasa a requerir el código de negocio (slug).
