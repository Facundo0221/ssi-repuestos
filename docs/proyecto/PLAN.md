# Plan vigente

> Última actualización: **2026-12-28**. Orden de trabajo acordado entre arquitecto y programador.

## 1. Camino corto: "2 clientes en el frontend nuevo" (~1–1,5 días de desarrollo)

| # | Tarea | Estimación | Notas |
|---|---|---|---|
| 1 | **B7 Locales** (CRUD) | 0,5–1 día | Mismo patrón que Usuarios. Preflight: contrato de `/locales/`, roles, módulos `locales` + `inventario` |
| 2 | **Cutover motorepuesto** | 0,5 día | Sin código: URL en `ssi-prod`, smoke de lectura con los 12 módulos ON, POS con stock, Historial, Cierre, Usuarios, Locales |
| — | URL pública de la pollería | externo | Depende del dueño del proyecto |

Al cerrar: pollería y repuestos operan en el frontend nuevo; Reportes, Auditoría e Importar siguen como "sección en construcción".

## 2. Paridad con el legacy (~2–3 días más)

| Tarea | Estimación |
|---|---|
| Reportes | 0,5–1 día |
| Auditoría | 0,5 día |
| Importar (PDF/Excel, B8) | 1–1,5 días |

Al cerrar: se puede retirar `dashboard4.html`.

## 3. Orden cronológico

```
B7 Locales
  → Cutover motorepuesto            (2 clientes en el frontend nuevo)
  → B8 Importar + Reportes + Auditoría   (paridad; retirar el legacy)
  → S5 Panel super-admin + hardening     (3er cliente sin SSH)
  → [esperar al primer cliente pagando]
  → Fase 2: S7 seguridad, S8 operación, S9 cobro manual
  → [esperar 5+ clientes o pedidos concretos]
  → Fase 3: módulos a demanda
  → [5–10 clientes pagando] transición a VPS
```

| Hito | Cuándo (estimado) |
|---|---|
| 2 clientes en el frontend nuevo | ~2 días de desarrollo + coordinación |
| Paridad con el legacy | ~5 días de desarrollo |
| 3er cliente sin SSH | ~1,5 semanas (S5) |
| Operar 2–4 clientes sin intervención diaria | ~6 semanas (Fase 2) |

## 4. Backlog de hardening (entra en S5 salvo que un sprint toque el mismo código)

| Ítem | Prioridad |
|---|---|
| `POST /usuarios/` debe rechazar `rol: "root"` (hoy el PATCH lo prohíbe y el POST lo permite) | Media |
| `DELETE /usuarios/{id}`: solo con 0 referencias (hoy puede fallar por FK en otras tablas) | Media |
| "Otro root" manejable (editar/desactivar) | Media |
| `id` en `/tenant/config` para detectar "soy yo" sin depender del username | Baja |
| `username` editable en PATCH, con unicidad | Baja |
| `nombre_real: null` en `UsuarioUpdate`: decidir si acepta null o cadena vacía | Baja |
| Longitud máxima de `username` alineada con el modelo (la UI usa `maxlength=50`) | Baja |
| "Vendedor requiere local": hoy es regla solo de la UI | Baja |
| Paginación y filtros server-side en `/usuarios/` (cuando haya más de 100) | Baja |
| `motivo` del ajuste de stock con `max_length=200` en el schema | Baja |
| `cantidad == 0` en ajuste de stock → 400 | Baja |
| Idempotency key en ventas, carrito persistente, comprobante imprimible | Baja |
| `anular_venta` usa `utcnow()` sin zona | Baja |
| Licencia del repo (PolyForm Noncommercial) | Baja |

## 5. Entregables de S5 (panel super-admin)

| Componente | Días |
|---|---|
| Panel `/platform` separado de la app cliente: login de super-admin, alta de cliente por UI (slug, nombre, plantilla, plan, admin), toggle de módulos, estado de suscripción, suplantación auditada, comparación de plantillas | ~8 |
| Backend de `platform_users` (hoy sin acceso para `app_user`) | incluido |
| Hardening del backlog anterior | ~1,5 |
| Zona horaria en `/tenant/config`, `/health/db`, chequeo de Alembic al arrancar el backend | incluido |

Motivo: hoy dar de alta un cliente es SSH + CLI. Para crecer más allá de los primeros clientes, el panel es el requisito real.
