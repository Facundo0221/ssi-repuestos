# Futuro del SaaS

> Última actualización: **2026-12-28**. Visión de mediano plazo; el orden concreto vive en `PLAN.md`.

## 1. Fase 2 — Operación confiable (~24 días; empieza con el primer cliente pagando)

| Sprint                            | Contenido                                                                                                                                                                                                | Días |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---- |
| **S7 Seguridad**                  | Rate limiting en login, cambio de contraseña obligatorio en el primer ingreso, rotación de secretos, auditoría unificada, tests de IDOR entre tenants, sesión con refresh, checklist XSS/CSRF/IDOR en CI | 8    |
| **S8 Operación y CI/CD**          | Logs JSON con `tenant_id`, alerta de caída al celular, restauración mensual del backup en staging, entorno de staging, deploy automático, backup offsite verificado                                      | 8    |
| **S9 Cobro manual y rendimiento** | `paid_until` en `tenants`, registro de pagos con comprobante, suspensión/reactivación manual, reportes como agregaciones SQL, índices con `tenant_id` al frente, retirar `productos.stock` derivado      | 8    |

Sin un cliente pagando, estos sprints no tienen con qué validarse.

## 2. Fase 3 — Producto (módulos a demanda)

Regla: **módulo si lo piden 2 clientes; campo personalizado si lo pide 1**.

| Módulo | Alcance | Candidato | Días |
|---|---|---|---|
| Clientes y pagos mixtos | Ficha, historial de compras | Pollería o repuestos | 10 |
| Proveedores y compras | Órdenes de compra, ingreso a stock | Repuestos | 12 |
| Vencimientos y lotes | Vencimiento por lote, alerta de próximos a vencer | Pollería | 6 |
| Código de barras / PLU | Lector y balanza | Pollería | 4–6 |
| Ofertas | Precio promocional | Pollería | 3–4 |
| Variantes | Talle, color, medida | Cualquiera | 4–5 |
| Campos personalizados por tenant | `field_definitions`, atributos JSONB | S6 | 6–8 |
| Compatibilidades | Relacional en lugar de `moto_*` | Repuestos | 4–6 |
| PWA móvil | Venta y consulta desde el celular | Con uso real | 12 |
| Catálogo web / e-commerce | Sitio público por tenant, carrito, pedidos | Solo si un cliente lo pide (implica dominio y hosting fuera de casa) | 25 |
| Facturación electrónica ARCA | Integración con proveedor | Solo si un cliente lo necesita | 15 |
| API pública y reportes avanzados | Tokens por tenant, webhooks | Por definir | — |

La venta por peso ya funciona (cantidades decimales en kg); el módulo `venta_por_peso` es cosmético.

## 3. Escalabilidad

| Disparador | Acción |
|---|---|
| 5–10 clientes pagando | Pasar de hosting en casa a un VPS con dominio propio |
| 10+ clientes | Separar frontend/backend, CDN, posible Redis para caché y configuración |
| 3+ sucursales por cliente | Optimizar consultas e índices con `tenant_id` al frente |
| Un cliente pide SLA | Contrato, monitoreo, alertas, backups verificados, uptime acordado |
| Datos personales en serio | Ley 25.326: contrato simple, exportación y borrado por tenant, registro de accesos |
| Un cliente grande | Esquema o base por tenant (opción futura) |

## 4. Riesgos vivos

| Riesgo | Mitigación |
|---|---|
| Fuga de datos entre tenants (riesgo #1) | RLS + `app_user` + `tenant_id` en la app + test AST + test cross-tenant; revisar en cada sprint |
| Hosting en casa | UPS, HTTPS, backup offsite cifrado, restore test mensual; VPS con 3+ clientes |
| Pérdida de datos por operación | Backup previo al deploy, cron diario, restore test, nunca `down -v` |
| Migración silenciosa en deploy | `deploy.sh` compara la base con el head del backend y aborta si difieren |
| Secretos filtrados | Rotación; clave privada de age y `.env.prod` fuera del servidor (pendiente de confirmar) |
| Un solo desarrollador con IA | Tests como red de seguridad, revisión del arquitecto, checklists en CI (Fase 2) |
| Pedidos fuera de alcance | Regla de los 2 clientes para crear módulos |
| Datos personales y legales | Reevaluar antes de cobrar |
