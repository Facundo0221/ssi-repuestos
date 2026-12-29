# ssi-repuestos

SaaS **multi-tenant y multi-nicho** para comercios: ventas, catálogo, locales, cierre de caja y reportes.
Nació como panel para un negocio de repuestos de motos (el tenant "legacy", `motorepuesto`) y hoy se
adapta a otros rubros activando o desactivando **módulos** por negocio (por ejemplo, una pollería que
vende por kg y no maneja stock).

> Estado, decisiones y pendientes: [`ESTADO_ACTUAL.md`](ESTADO_ACTUAL.md).

## Stack

| Capa | Tecnología |
|---|---|
| Backend | FastAPI, SQLAlchemy 2.0, Alembic, Python 3.11 |
| Base de datos | PostgreSQL 16 con Row Level Security |
| Frontend nuevo | Vite 6 + Alpine.js (build CSP), en `frontend/` (en construcción) |
| Frontend legacy | `frontend/dashboard4.html` servido por nginx (sigue en producción hasta el cutover) |
| Tests | pytest (backend), Playwright (e2e) |
| Infra | Docker Compose, GitHub Actions |

Todo corre en Docker: no hace falta tener Python ni Node instalados en la máquina.

## Estructura

```
backend/            API (app/), migraciones (alembic), tests (tests/)
  app/routers/      auth, usuarios, locales, categorias, productos, ventas, importar, config
  app/core/         tenant, módulos y plantillas (catalog.py), seeds, modelos de plataforma
frontend/           dashboard4.html (legacy) + app nueva en src/ (Vite + Alpine CSP)
e2e/                tests Playwright: tests/ (legacy) y tests-new/ (frontend nuevo)
docker-compose.yml          stack de desarrollo (db, backend, frontend, migrate)
docker-compose.test.yml     base temporal y runner de pytest
docker-compose.e2e.yml      frontend legacy + frontend nuevo + Playwright
.github/workflows/ci.yml    pytest + ruff + check_schema + e2e
```

## Cómo levantarlo

```bash
docker compose up -d --build
```

Servicios: `db` (Postgres), `migrate` (corre las migraciones y el seed y termina), `backend` (FastAPI
en el puerto 8000, **solo dentro de la red de Docker**) y `frontend` (nginx, expone el puerto **80** con
el panel legacy y el proxy `/api/`).

> **Regla:** después de cambiar código del backend, reconstruir antes de probar contra el stack:
> `docker compose up -d --build backend`. Si el contenedor sigue figurando `Running` en vez de
> `Recreated`, forzar con `docker compose up -d --force-recreate backend`.
> **Nunca** usar `docker compose down -v`: borra los datos de desarrollo.

### Frontend nuevo (en desarrollo)

Se construye con Docker y se sirve aparte en el puerto 8081, conectado a la red del stack para que `/api/`
llegue al backend:

```bash
docker compose -f docker-compose.e2e.yml build frontend-new
NET=$(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}' motorespuesto_db)
docker run --rm -p 8081:80 --network "$NET" ssi-e2e-frontend-new
```

Luego abrir `http://localhost:8081`. El build corre `eslint` y `vite build` dentro de la imagen.

## Tests

```bash
# Backend (pytest contra un Postgres 16 temporal)
docker compose -f docker-compose.test.yml run --rm tests -q

# Lint y esquema
docker compose -f docker-compose.test.yml run --rm --entrypoint sh tests -c "ruff check . && python -m scripts.check_schema"

# End to end (legacy + frontend nuevo)
docker compose -f docker-compose.e2e.yml build
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose -f docker-compose.e2e.yml run --rm e2e
docker compose -f docker-compose.e2e.yml down
```

El `conftest` aborta si la base de pruebas no termina en `_test`, así que los tests no pueden tocar los
datos de desarrollo.

## Multi-tenancy

- **Una sola base compartida**, con `tenant_id` en cada tabla de negocio.
- **Cuatro barreras**: filtro automático del ORM (`TenantMixin`), asignación de `tenant_id` en
  `before_flush`, SQL crudo con `AND tenant_id = :tid` explícito y **RLS de Postgres** como última barrera.
- El backend conecta con el rol `app_user` (sin superusuario y sin `BYPASSRLS`); las migraciones y la CLI usan
  `postgres`.
- **Login**: `negocio` (slug) + usuario + contraseña. El JWT lleva el `tid` del tenant.
- **Módulos**: 20 en el catálogo, activables por negocio y agrupados en plantillas (Repuestos, Venta de
  productos, Genérica). `GET /tenant/config` le dice al frontend qué mostrar.

## Dar de alta un negocio

```bash
PROVISION_PASSWORD='<clave-del-admin>' docker compose run --rm -e PROVISION_PASSWORD migrate \
  python -m app.scripts.cli_provision --slug <slug> --nombre "<Nombre>" \
  --template venta-productos --admin-user admin [--dry-run]
```

Crea el tenant, activa los módulos de la plantilla, un local "Principal" y un usuario `admin` (root)
asignado a ese local. Probar siempre primero con `--dry-run`.

**Nunca hacer ventas de prueba en un negocio real**: quedarían en su historial.

## Convenciones

- Comentarios y mensajes en español.
- Esquema solo con Alembic (sin `create_all`). Las migraciones que tocan `server_default` se escriben a mano.
- Cada cambio de backend lleva tests, y `pytest`, `ruff` y `check_schema` tienen que pasar antes de commitear.
- La interfaz nueva no usa scripts ni estilos en línea (CSP estricta) y las rutas son de hash (`#/ventas`).# ssi-repuestos

SaaS **multi-tenant y multi-nicho** para comercios: ventas, catálogo, locales, cierre de caja y reportes.
Nació como panel para un negocio de repuestos de motos (el tenant "legacy", `motorepuesto`) y hoy se
adapta a otros rubros activando o desactivando **módulos** por negocio (por ejemplo, una pollería que
vende por kg y no maneja stock).

> Estado, decisiones y pendientes: [`ESTADO_ACTUAL.md`](ESTADO_ACTUAL.md).

## Stack

| Capa | Tecnología |
|---|---|
| Backend | FastAPI, SQLAlchemy 2.0, Alembic, Python 3.11 |
| Base de datos | PostgreSQL 16 con Row Level Security |
| Frontend nuevo | Vite 6 + Alpine.js (build CSP), en `frontend/` (en construcción) |
| Frontend legacy | `frontend/dashboard4.html` servido por nginx (sigue en producción hasta el cutover) |
| Tests | pytest (backend), Playwright (e2e) |
| Infra | Docker Compose, GitHub Actions |

Todo corre en Docker: no hace falta tener Python ni Node instalados en la máquina.

## Estructura

```
backend/            API (app/), migraciones (alembic), tests (tests/)
  app/routers/      auth, usuarios, locales, categorias, productos, ventas, importar, config
  app/core/         tenant, módulos y plantillas (catalog.py), seeds, modelos de plataforma
frontend/           dashboard4.html (legacy) + app nueva en src/ (Vite + Alpine CSP)
e2e/                tests Playwright: tests/ (legacy) y tests-new/ (frontend nuevo)
docker-compose.yml          stack de desarrollo (db, backend, frontend, migrate)
docker-compose.test.yml     base temporal y runner de pytest
docker-compose.e2e.yml      frontend legacy + frontend nuevo + Playwright
.github/workflows/ci.yml    pytest + ruff + check_schema + e2e
```

## Cómo levantarlo

```bash
docker compose up -d --build
```

Servicios: `db` (Postgres), `migrate` (corre las migraciones y el seed y termina), `backend` (FastAPI
en el puerto 8000, **solo dentro de la red de Docker**) y `frontend` (nginx, expone el puerto **80** con
el panel legacy y el proxy `/api/`).

> **Regla:** después de cambiar código del backend, reconstruir antes de probar contra el stack:
> `docker compose up -d --build backend`. Si el contenedor sigue figurando `Running` en vez de
> `Recreated`, forzar con `docker compose up -d --force-recreate backend`.
> **Nunca** usar `docker compose down -v`: borra los datos de desarrollo.

### Frontend nuevo (en desarrollo)

Se construye con Docker y se sirve aparte en el puerto 8081, conectado a la red del stack para que `/api/`
llegue al backend:

```bash
docker compose -f docker-compose.e2e.yml build frontend-new
NET=$(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}' motorespuesto_db)
docker run --rm -p 8081:80 --network "$NET" ssi-e2e-frontend-new
```

Luego abrir `http://localhost:8081`. El build corre `eslint` y `vite build` dentro de la imagen.

## Tests

```bash
# Backend (pytest contra un Postgres 16 temporal)
docker compose -f docker-compose.test.yml run --rm tests -q

# Lint y esquema
docker compose -f docker-compose.test.yml run --rm --entrypoint sh tests -c "ruff check . && python -m scripts.check_schema"

# End to end (legacy + frontend nuevo)
docker compose -f docker-compose.e2e.yml build
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose -f docker-compose.e2e.yml run --rm e2e
docker compose -f docker-compose.e2e.yml down
```

El `conftest` aborta si la base de pruebas no termina en `_test`, así que los tests no pueden tocar los
datos de desarrollo.

## Multi-tenancy

- **Una sola base compartida**, con `tenant_id` en cada tabla de negocio.
- **Cuatro barreras**: filtro automático del ORM (`TenantMixin`), asignación de `tenant_id` en
  `before_flush`, SQL crudo con `AND tenant_id = :tid` explícito y **RLS de Postgres** como última barrera.
- El backend conecta con el rol `app_user` (sin superusuario y sin `BYPASSRLS`); las migraciones y la CLI usan
  `postgres`.
- **Login**: `negocio` (slug) + usuario + contraseña. El JWT lleva el `tid` del tenant.
- **Módulos**: 20 en el catálogo, activables por negocio y agrupados en plantillas (Repuestos, Venta de
  productos, Genérica). `GET /tenant/config` le dice al frontend qué mostrar.

## Dar de alta un negocio

```bash
PROVISION_PASSWORD='<clave-del-admin>' docker compose run --rm -e PROVISION_PASSWORD migrate \
  python -m app.scripts.cli_provision --slug <slug> --nombre "<Nombre>" \
  --template venta-productos --admin-user admin [--dry-run]
```

Crea el tenant, activa los módulos de la plantilla, un local "Principal" y un usuario `admin` (root)
asignado a ese local. Probar siempre primero con `--dry-run`.

**Nunca hacer ventas de prueba en un negocio real**: quedarían en su historial.

## Convenciones

- Comentarios y mensajes en español.
- Esquema solo con Alembic (sin `create_all`). Las migraciones que tocan `server_default` se escriben a mano.
- Cada cambio de backend lleva tests, y `pytest`, `ruff` y `check_schema` tienen que pasar antes de commitear.
- La interfaz nueva no usa scripts ni estilos en línea (CSP estricta) y las rutas son de hash (`#/ventas`).# ssi-repuestos

SaaS **multi-tenant y multi-nicho** para comercios: ventas, catálogo, locales, cierre de caja y reportes.
Nació como panel para un negocio de repuestos de motos (el tenant "legacy", `motorepuesto`) y hoy se
adapta a otros rubros activando o desactivando **módulos** por negocio (por ejemplo, una pollería que
vende por kg y no maneja stock).

> Estado, decisiones y pendientes: [`ESTADO_ACTUAL.md`](ESTADO_ACTUAL.md).

## Stack

| Capa | Tecnología |
|---|---|
| Backend | FastAPI, SQLAlchemy 2.0, Alembic, Python 3.11 |
| Base de datos | PostgreSQL 16 con Row Level Security |
| Frontend nuevo | Vite 6 + Alpine.js (build CSP), en `frontend/` (en construcción) |
| Frontend legacy | `frontend/dashboard4.html` servido por nginx (sigue en producción hasta el cutover) |
| Tests | pytest (backend), Playwright (e2e) |
| Infra | Docker Compose, GitHub Actions |

Todo corre en Docker: no hace falta tener Python ni Node instalados en la máquina.

## Estructura

```
backend/            API (app/), migraciones (alembic), tests (tests/)
  app/routers/      auth, usuarios, locales, categorias, productos, ventas, importar, config
  app/core/         tenant, módulos y plantillas (catalog.py), seeds, modelos de plataforma
frontend/           dashboard4.html (legacy) + app nueva en src/ (Vite + Alpine CSP)
e2e/                tests Playwright: tests/ (legacy) y tests-new/ (frontend nuevo)
docker-compose.yml          stack de desarrollo (db, backend, frontend, migrate)
docker-compose.test.yml     base temporal y runner de pytest
docker-compose.e2e.yml      frontend legacy + frontend nuevo + Playwright
.github/workflows/ci.yml    pytest + ruff + check_schema + e2e
```

## Cómo levantarlo

```bash
docker compose up -d --build
```

Servicios: `db` (Postgres), `migrate` (corre las migraciones y el seed y termina), `backend` (FastAPI
en el puerto 8000, **solo dentro de la red de Docker**) y `frontend` (nginx, expone el puerto **80** con
el panel legacy y el proxy `/api/`).

> **Regla:** después de cambiar código del backend, reconstruir antes de probar contra el stack:
> `docker compose up -d --build backend`. Si el contenedor sigue figurando `Running` en vez de
> `Recreated`, forzar con `docker compose up -d --force-recreate backend`.
> **Nunca** usar `docker compose down -v`: borra los datos de desarrollo.

### Frontend nuevo (en desarrollo)

Se construye con Docker y se sirve aparte en el puerto 8081, conectado a la red del stack para que `/api/`
llegue al backend:

```bash
docker compose -f docker-compose.e2e.yml build frontend-new
NET=$(docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{end}}' motorespuesto_db)
docker run --rm -p 8081:80 --network "$NET" ssi-e2e-frontend-new
```

Luego abrir `http://localhost:8081`. El build corre `eslint` y `vite build` dentro de la imagen.

## Tests

```bash
# Backend (pytest contra un Postgres 16 temporal)
docker compose -f docker-compose.test.yml run --rm tests -q

# Lint y esquema
docker compose -f docker-compose.test.yml run --rm --entrypoint sh tests -c "ruff check . && python -m scripts.check_schema"

# End to end (legacy + frontend nuevo)
docker compose -f docker-compose.e2e.yml build
HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose -f docker-compose.e2e.yml run --rm e2e
docker compose -f docker-compose.e2e.yml down
```

El `conftest` aborta si la base de pruebas no termina en `_test`, así que los tests no pueden tocar los
datos de desarrollo.

## Multi-tenancy

- **Una sola base compartida**, con `tenant_id` en cada tabla de negocio.
- **Cuatro barreras**: filtro automático del ORM (`TenantMixin`), asignación de `tenant_id` en
  `before_flush`, SQL crudo con `AND tenant_id = :tid` explícito y **RLS de Postgres** como última barrera.
- El backend conecta con el rol `app_user` (sin superusuario y sin `BYPASSRLS`); las migraciones y la CLI usan
  `postgres`.
- **Login**: `negocio` (slug) + usuario + contraseña. El JWT lleva el `tid` del tenant.
- **Módulos**: 20 en el catálogo, activables por negocio y agrupados en plantillas (Repuestos, Venta de
  productos, Genérica). `GET /tenant/config` le dice al frontend qué mostrar.

## Dar de alta un negocio

```bash
PROVISION_PASSWORD='<clave-del-admin>' docker compose run --rm -e PROVISION_PASSWORD migrate \
  python -m app.scripts.cli_provision --slug <slug> --nombre "<Nombre>" \
  --template venta-productos --admin-user admin [--dry-run]
```

Crea el tenant, activa los módulos de la plantilla, un local "Principal" y un usuario `admin` (root)
asignado a ese local. Probar siempre primero con `--dry-run`.

**Nunca hacer ventas de prueba en un negocio real**: quedarían en su historial.

## Convenciones

- Comentarios y mensajes en español.
- Esquema solo con Alembic (sin `create_all`). Las migraciones que tocan `server_default` se escriben a mano.
- Cada cambio de backend lleva tests, y `pytest`, `ruff` y `check_schema` tienen que pasar antes de commitear.
- La interfaz nueva no usa scripts ni estilos en línea (CSP estricta) y las rutas son de hash (`#/ventas`).

<!-- CHECKPOINT:INICIO -->
## Estado del proyecto

> Checkpoint **2026-12-28**. El detalle, el plan y la metodología viven en [`docs/proyecto/`](docs/proyecto/).

| | |
|---|---|
| Tests | 292 pytest + 91 e2e |
| Migraciones | Alembic head `e6f7a8b9c0d1` |
| Producción | `pollo-juan` operativo; `motorepuesto` pendiente de pasar al frontend nuevo |
| Frontend nuevo | Login, Panel, Ventas (POS), Historial, Cierre de caja, Productos, Categorías, Ajuste de stock, Usuarios, cambio de contraseña |
| Próximo | **B7 Locales** → cutover de motorepuesto → Importar, Reportes y Auditoría → panel super-admin |

Documentos:

- [Estado](docs/proyecto/ESTADO.md): situación técnica, avance por fase y pendientes operativos.
- [Plan vigente](docs/proyecto/PLAN.md): orden de trabajo, estimaciones y backlog de hardening.
- [Metodología](docs/proyecto/METODOLOGIA.md): cómo trabajan arquitecto y programador, reglas de entrega y de operación.
- [Futuro](docs/proyecto/FUTURO.md): operación confiable, módulos a demanda, escalabilidad y riesgos.
<!-- CHECKPOINT:FIN -->
