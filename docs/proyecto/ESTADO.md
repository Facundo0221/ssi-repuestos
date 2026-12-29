# Estado del proyecto

> Última actualización: **2026-12-28** (checkpoint tras B7 Usuarios).
> Fuente: plan del arquitecto + verificación contra el repo y la producción.
> Se actualiza en cada checkpoint con un commit `docs:` que toca solo `docs/proyecto/` y el bloque de estado del README.

## 1. Resumen técnico

| Ítem | Estado |
|---|---|
| Rama `main` | B7 Usuarios incluido (frontend nuevo) |
| Tests | 292 pytest (backend) + 91 e2e (frontend nuevo) |
| Migraciones | Alembic head `e6f7a8b9c0d1` |
| Stack | FastAPI + SQLAlchemy 2.0 + Postgres 16 + Alembic; frontend nuevo Vite 6 + Alpine (build CSP); Docker Compose |
| Aislamiento multi-tenant | Hook ORM + `before_flush` + SQL con `tenant_id` + RLS (11 tablas); el backend corre como `app_user`, migraciones/CLI como `postgres` |
| Producción (`ssi-prod`) | 4 servicios sanos (db, backend, frontend legacy, frontend nuevo) + job `migrate` |
| Tenants en producción | `pollo-juan` (pollería, 8 módulos ON, operativo) y `motorepuesto` (repuestos, tenant limpio con root; sin migrar al frontend nuevo) |
| Desarrollo | Stack `motorespuesto_*` (puerto 80) intacto: es el piloto con datos reales de repuestos |
| Backups | Cifrados (age), diarios por cron, copia semanal, restore test mensual |
| Deploy | `scripts/deploy.sh <tag>`: backup previo, build de todos los servicios, migración y chequeo de que la base quedó en el head del backend |

## 2. Avance por fase

| Fase / sprint | Estado |
|---|---|
| **Fase 0** — Saneamiento (S0) | ✅ |
| **S1** — Núcleo de datos multi-tenant | ✅ |
| **Track A / A.2** — Frontend Nivel 1 sobre el legacy | ✅ |
| **Track B** — Frontend nuevo | en curso (ver tabla siguiente) |
| **S5** — Panel super-admin + hardening | 🔴 después de Track B |
| **Fase 2** — Operación confiable (S7–S9) | 🔴 con el primer cliente pagando |
| **Fase 3** — Producto (módulos a demanda) | 🔴 a demanda |

### Track B — detalle

| Paso                             | Contenido                                                      | Estado        |
| -------------------------------- | -------------------------------------------------------------- | ------------- |
| B0–B1                            | Setup, login, shell y guard de rutas                           | ✅             |
| B2a / B2b                        | Backend `/ventas/panel` + Dashboard                            | ✅             |
| B3a, B3-pre                      | Backend: stock decimal, categorías, inactivos                  | ✅             |
| B3.1 / B3.2                      | Categorías y Productos                                         | ✅             |
| B3.3                             | Ajustar stock desde Productos                                  | ✅             |
| B4-pre                           | `Venta.medio_pago`, redondeo, cierre                           | ✅             |
| B4.1 / B4.2                      | POS pollería y POS repuestos (stock por local, límites, chips) | ✅             |
| B5a / B5b                        | Historial de ventas + anular                                   | ✅             |
| B6                               | Cierre de caja                                                 | ✅             |
| Change-password                  | Backend (`password_version`) + frontend                        | ✅             |
| Rollout pollería                 | Primer deploy a `ssi-prod`, backups, smoke                     | ✅             |
| **B7 Usuarios**                  | Solo root; self-edit; desactivar/reactivar                     | ✅             |
| **B7 Locales**                   | CRUD de locales                                                | ▶ **próximo** |
| Cutover motorepuesto             | Frontend nuevo para repuestos (sin código)                     | 🔴            |
| B8 Importar, Reportes, Auditoría | Paridad con el legacy                                          | 🔴            |

## 3. Pendientes operativos (no bloquean el desarrollo)

| Pendiente | Responsable |
|---|---|
| URL pública del frontend nuevo (dominio/HTTPS), luego actualizar `ALLOWED_ORIGINS` | Dueño del proyecto |
| Guardar la clave privada de age y una copia de `.env.prod` **fuera del servidor** | Dueño del proyecto |
| Entregar las credenciales de `pollo-juan` por canal seguro y borrar el archivo temporal | Dueño del proyecto |
| Revisar que el cron de backup diario esté generando archivos (`/opt/ssi-backups`, log `/var/log/ssi-backup.log`) | Dueño del proyecto |
| Limpiar los dumps y los volúmenes viejos por nombre (nunca con `-v`) | Dueño del proyecto |
| Actualizar `ARQUITECTURA.md` (desactualizado: head de migración y stack) | Arquitecto |

## 4. Decisiones vigentes

- Track B (frontend nuevo) se completa **antes** que S5.
- Hosting, dominio y HTTPS son responsabilidad del dueño del proyecto.
- La pollería no usa el frontend legacy.
- La gestión de usuarios es solo para root (el backend exige `require_root` en todo `/usuarios`).
- No hay borrado de usuarios en la UI: se desactivan (el DELETE del backend no contempla las FK).
- Un módulo nuevo se justifica si lo piden 2 clientes; si lo pide 1, es un campo personalizado.
