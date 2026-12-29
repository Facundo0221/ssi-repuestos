# Metodología de trabajo: arquitecto y programador

> Última actualización: **2026-12-28**. Describe cómo se trabaja y qué se aprendió para hacerlo más rápido y con menos retrabajo.

## 1. Roles

| Rol                    | Responsabilidad                                                                                                                  | No hace                                                        |
| ---------------------- | -------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| **Dueño del proyecto** | Prioriza, corre los scripts, hace commit y push, opera producción, decide hosting/dominio                                        | —                                                              |
| **Arquitecto**         | Define el plan de cada paso (contratos, reglas, pruebas, estimación), mantiene el plan general y el backlog, revisa el resultado | No escribe código ni asume cómo es el repo                     |
| **Programador**        | Contrasta el plan con el código real, señala errores, entrega scripts reproducibles, verificación y commit                       | No toca el repo directamente: trabaja con lo que el dueño pega |

El programador **no tiene acceso al repositorio**: todo hecho que no esté en una salida pegada se pide con un comando de solo lectura.

## 2. Ciclo de un paso

1. **Plan del arquitecto**: alcance, contrato esperado, reglas, pruebas.
2. **Preflight del programador**: se pide en *un solo comando* de solo lectura todo lo que falta (routers, schemas, plantillas, specs, helpers).
3. **Contraste con el código real**: se listan las discrepancias (ver el catálogo de errores recurrentes) y se las manda al arquitecto antes de escribir código.
4. **Respuesta del arquitecto**: confirma o corrige. Las decisiones quedan explícitas.
5. **Script de entrega**: ediciones ancladas, todo o nada (ver sección 3).
6. **Verificación local** (sección 4).
7. **Commit con trazabilidad** (sección 5) y push.
8. **CI verde** antes de dar el paso por cerrado.
9. **Mensaje para el arquitecto**: qué se hizo, desvíos justificados, pendientes y backlog nuevo.
10. **Checkpoint** (este directorio) cuando se cierra un bloque grande.

## 3. Reglas del script de entrega

- Cada edición lleva un **ancla** (texto exacto que debe aparecer una sola vez). Si alguna no coincide, el script **aborta sin escribir nada**.
- Un archivo nuevo que ya existe también aborta.
- Se valida todo en memoria antes de escribir.
- El script se prueba antes de entregarlo: sintaxis, aplicación sobre una copia con las anclas, ruta de aborto y `node --check` / `py_compile` del código insertado.
- Salida esperada documentada (`OK: editados N archivos, creados M`) para detectar desvíos a simple vista.
- Un script, un propósito: no se mezclan cambios no pedidos.

## 4. Verificación

| Qué | Cómo |
|---|---|
| Tests de backend | `docker compose -f docker-compose.test.yml run --rm tests -q` |
| Lint y esquema | `docker compose -f docker-compose.test.yml run --rm --entrypoint sh tests -c "pip install -q ruff && ruff check . && python -m scripts.check_schema"` y luego `docker compose -f docker-compose.test.yml down` |
| e2e del frontend | `docker compose -f docker-compose.e2e.yml build` y `HOST_UID=$(id -u) HOST_GID=$(id -g) docker compose -f docker-compose.e2e.yml run --rm e2e`, luego `down` |
| Lint del frontend | Corre dentro del build de `Dockerfile.vite` |

Los conteos de tests se registran en cada paso (hoy: 292 pytest y 91 e2e) para detectar tests que desaparecen.

## 5. Commits, CI y tags

- Un commit por paso, con mensaje descriptivo (`feat(frontend): …`, `fix(backend): …`, `docs: …`).
- Todo commit del programador lleva los trailers `Co-Authored-By` y `Claude-Session`, y se verifica con `git log -1 --format=%B | tail -3`.
- No se da un paso por cerrado sin CI verde.
- Tags de producción: no se etiqueta antes de que el CI pase; un tag ya publicado no se mueve (se crea otro).

## 6. Convenciones técnicas

**Frontend (Vite + Alpine CSP)**
- Las plantillas solo usan propiedades, getters y referencias a métodos. No admiten `&&`, `===`, ternarios, negación, funciones flecha, concatenación ni argumentos.
- Lo que necesita argumentos se resuelve con `data-*` leídos de `ev.currentTarget.dataset`, o con un método `vista(item)` que precalcula banderas por fila.
- `x-if` (no `x-show`) cuando el elemento no debe existir en el DOM (acciones prohibidas, campos no aplicables).
- Claves de `localStorage` con prefijo `ssi.`.
- Cada pantalla nueva: componente en su archivo, estilos propios, registro en `main.js`, ruta en `routes.js`, y specs e2e con el backend simulado.

**Backend**
- Todo dato de negocio lleva `tenant_id` y RLS; las consultas pasan por el hook del ORM.
- Las migraciones que agregan columnas deben ser **idempotentes** (`ADD COLUMN IF NOT EXISTS`): la base de tests se crea desde `models.py` antes de migrar.
- Las reglas de negocio viven en el backend; la UI no ofrece lo que el backend va a rechazar, pero no depende de eso para la seguridad.

## 7. Reglas de operación (inquebrantables)

- Nunca `docker compose down -v` ni `docker system prune --volumes`; nunca `--remove-orphans` en desarrollo.
- Backup (`pg_dump` o `scripts/backup.sh`) antes de cualquier operación destructiva sobre volúmenes o base.
- Nada de ventas de prueba ni cambios de contraseña en un tenant real: se ensaya en un tenant descartable y se borra.
- Contraseñas de clientes: generadas localmente, en un archivo con permisos 600, entregadas por canal seguro y borradas. Nunca en chats ni en commits.
- No se commitean `.env` ni `.env.prod`. La clave privada de backups no vive solo en el servidor.
- Deploy: `git fetch --tags --prune && git checkout <tag>` primero, y después `./scripts/deploy.sh <tag>` (el script en disco es el de la versión que se despliega).

## 8. Errores recurrentes y cómo evitarlos

| Error en el plan | Qué pasó | Cómo evitarlo |
|---|---|---|
| Asumir el shape de un endpoint | Campos o roles distintos a los reales (por ejemplo, todo `/usuarios` es solo root) | El arquitecto lista **preguntas de contrato**; el programador responde con el código |
| Sintaxis fuera de lo que admite Alpine CSP | Getters con argumentos, `&&` en plantillas | Usar `vista()` y `data-*`; revisar la sección 6 |
| Nombres de claves o stores inventados | `localStorage.setItem('token')` cuando la clave real es `ssi.token` | Leer el módulo real antes de planificar |
| Pruebas peligrosas en datos reales | Smoke de cambio de contraseña en un tenant de cliente | Siempre tenant descartable |
| Backend con reglas más estrictas que el plan | Self-edit: el PATCH propio da 403 si la *clave* viene, aunque el valor no cambie | Leer el router y las dependencias de rol |
| Deploy que no aplicó la migración | El job `migrate` usaba una imagen vieja y el backend nuevo consultaba una columna inexistente | `deploy.sh` construye todos los servicios y compara la base con el head del backend |
| Conteos de tests desalineados | Planes con totales que no sumaban | Contar los `test(` y los bucles que generan casos |

## 9. Cómo ser más eficientes

1. **Preflight único**: un solo comando de lectura con todos los archivos necesarios, en lugar de varias vueltas.
2. **Preguntas de contrato antes del framework**: el arquitecto empieza el plan con la lista de datos que necesita y el programador contesta con el código real; así el framework nace correcto.
3. **Decisiones en una tabla**: cada desvío del plan queda registrado con su motivo, para que el arquitecto confirme en una sola respuesta.
4. **Backlog con prioridad**: lo que no bloquea se anota (S5) y no frena el paso.
5. **Un paso, un commit, un CI**: pasos chicos y verificables. Si un paso necesita backend y frontend, el backend va primero en su propio commit.
6. **Verificación automática del plan contra el código**: antes de planificar una pantalla nueva, el arquitecto pide los patrones de la pantalla más parecida (por ejemplo, Categorías para un CRUD) y los reutiliza.
7. **Checkpoints**: al cerrar un bloque, actualizar estado, plan y backlog en este directorio para que cualquier sesión nueva arranque con contexto fiel.
8. **Mensajes con formato fijo**: estado, desvíos, pendientes, próximo paso.

## 10. Formato de los mensajes

**Programador → arquitecto**: qué se escribió y contra qué código real; discrepancias con el plan (con la línea o el contrato que las prueba); decisiones propias y su motivo; conteo de tests; backlog nuevo.

**Arquitecto → programador**: confirmaciones y correcciones por ítem; decisiones tomadas; próximo paso con su preflight; estimaciones; riesgos nuevos.
