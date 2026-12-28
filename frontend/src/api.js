import { getItem } from './storage.js';

const API = '/api';

// Un 401 en cualquier pantalla cierra la sesion: main.js registra el manejador.
let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn;
}

function cabeceras() {
  const token = getItem('token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function mensajeDeError(res, porDefecto) {
  const cuerpo = await res.json().catch(() => ({}));
  return typeof cuerpo.detail === 'string' ? cuerpo.detail : porDefecto;
}

export async function apiGet(ruta) {
  const res = await fetch(API + ruta, { headers: cabeceras() });
  if (res.status === 401) {
    onUnauthorized();
    throw new Error('Sesión vencida');
  }
  if (!res.ok) throw new Error(await mensajeDeError(res, `Error ${res.status}`));
  return res.json();
}

// /auth/login recibe form-urlencoded (no JSON) y devuelve { access_token, usuario }.
export async function loginRequest(negocio, username, password) {
  const res = await fetch(API + '/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ negocio, username, password }),
  });
  if (!res.ok) {
    throw new Error(await mensajeDeError(res, 'Negocio, usuario o contraseña incorrectos'));
  }
  return res.json();
}

export function fetchTenantConfig() {
  return apiGet('/tenant/config');
}

// Dashboard: hoy, serie de 7 dias y ventas recientes (sin local_id = todos los locales).
export function fetchPanel(localId) {
  const q = localId === null || localId === undefined ? '' : `?local_id=${localId}`;
  return apiGet('/ventas/panel' + q);
}

// Contadores de stock (productos_sin_stock, productos_stock_bajo).
export function fetchGenerales() {
  return apiGet('/ventas/estadisticas/generales');
}

// Solo alimenta la lista "A reponer".
export function fetchStockBajo() {
  return apiGet('/productos/?stock_bajo=true&limit=200');
}

export function fetchLocales() {
  return apiGet('/locales/');
}

// ── Categorias y subcategorias (B3.1) ────────────────────────────────────────
// FastAPI devuelve `detail` como texto o, en un 422, como lista de { msg }.
function textoDeDetalle(detail, porDefecto) {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail) && detail.length > 0 && typeof detail[0].msg === 'string') {
    return detail[0].msg.replace(/^Value error, /, '');
  }
  return porDefecto;
}

async function apiSend(metodo, ruta, cuerpo) {
  const init = { method: metodo, headers: cabeceras() };
  if (cuerpo !== undefined) {
    init.headers = { ...init.headers, 'Content-Type': 'application/json' };
    init.body = JSON.stringify(cuerpo);
  }
  const res = await fetch(API + ruta, init);
  if (res.status === 401) {
    onUnauthorized();
    throw new Error('Sesión vencida');
  }
  if (!res.ok) {
    const cuerpoError = await res.json().catch(() => ({}));
    throw new Error(textoDeDetalle(cuerpoError.detail, `Error ${res.status}`));
  }
  return res.status === 204 ? null : res.json();
}

export function fetchCategorias() {
  return apiGet('/categorias/');
}

export function fetchSubcategorias(categoriaId) {
  return apiGet(`/categorias/${categoriaId}/subcategorias`);
}

export function crearCategoria(nombre) {
  return apiSend('POST', '/categorias/', { nombre });
}

export function crearSubcategoria(categoriaId, nombre) {
  return apiSend('POST', '/categorias/subcategorias', { nombre, categoria_id: categoriaId });
}

export function editarCategoria(id, nombre) {
  return apiSend('PATCH', `/categorias/${id}`, { nombre });
}

export function eliminarCategoria(id) {
  return apiSend('DELETE', `/categorias/${id}`);
}

export function editarSubcategoria(id, nombre) {
  return apiSend('PATCH', `/categorias/subcategorias/${id}`, { nombre });
}

export function eliminarSubcategoria(id) {
  return apiSend('DELETE', `/categorias/subcategorias/${id}`);
}

// ── Productos (B3.2) ─────────────────────────────────────────────────────────
// Una sola carga (hasta 1000) con inactivos incluidos: los filtros se aplican en el cliente.
export function fetchProductos() {
  return apiGet('/productos/?limit=1000&incluir_inactivos=true');
}

export function crearProducto(cuerpo) {
  return apiSend('POST', '/productos/', cuerpo);
}

// Editar, desactivar ({ activo: false }) y reactivar ({ activo: true }) son el mismo PATCH.
export function editarProducto(id, cambios) {
  return apiSend('PATCH', `/productos/${id}`, cambios);
}

// ── Ventas / POS (B4.1) ──────────────────────────────────────────────────────
// Solo productos activos (sin incluir_inactivos); el filtrado se hace en el cliente.
export function fetchProductosVenta(localId) {
  const ruta = '/productos/?limit=1000';
  // Con inventario el catalogo se pide por local: solo asi viene stock_local.
  return apiGet(localId === null || localId === undefined ? ruta : `${ruta}&local_id=${localId}`);
}

export function crearVenta(localId, cuerpo) {
  return apiSend('POST', `/ventas/local/${localId}`, cuerpo);
}

// ── Historial de ventas (B5b) ────────────────────────────────────────────────
export function fetchVentasLocal(localId, { desde, hasta, anuladas, limit }) {
  const p = new URLSearchParams({ skip: '0', limit: String(limit) });
  if (desde) p.set('fecha_desde', desde);
  if (hasta) p.set('fecha_hasta', hasta);
  if (anuladas) p.set('incluir_anuladas', 'true');
  return apiGet(`/ventas/local/${localId}?${p.toString()}`);
}

export function anularVenta(localId, ventaId, motivo) {
  return apiSend('POST', `/ventas/local/${localId}/${ventaId}/anular`, motivo ? { motivo } : {});
}

// ── Cierre de caja (B6b) ─────────────────────────────────────────────────────
export function fetchCierreCaja(localId, fecha) {
  const p = new URLSearchParams({ local_id: String(localId), fecha });
  return apiGet(`/ventas/cierre-caja?${p.toString()}`);
}

// Cambio de contraseña propio. Devuelve { access_token, usuario }: el token viejo deja de valer.
// Un 400 (actual incorrecta) no cierra la sesion; solo un 401 lo hace.
export function cambiarPassword(passwordActual, passwordNueva) {
  return apiSend('POST', '/auth/change-password', {
    password_actual: passwordActual,
    password_nueva: passwordNueva,
  });
}

// Ajuste manual de stock de un producto en un local (cantidad firmada: positiva entra, negativa sale).
// Responde con stock_antes / stock_despues (totales, suma de todos los locales) como strings decimales.
export function ajustarStock(id, cuerpo) {
  return apiSend('POST', `/productos/${id}/ajuste-stock`, cuerpo);
}

// ── Usuarios (B7) ────────────────────────────────────────────────────────────
// Solo root. GET devuelve la lista completa (activos e inactivos), sin paginar.
export function fetchUsuarios() {
  return apiGet('/usuarios/');
}

// Body: { username, password, rol, nombre_real?, local_id? }. Siempre nace activo.
export function crearUsuario(cuerpo) {
  return apiSend('POST', '/usuarios/', cuerpo);
}

// Body parcial: nombre_real, rol, local_id, activo, password. No existe DELETE en la UI (se desactiva).
export function editarUsuario(id, cuerpo) {
  return apiSend('PATCH', `/usuarios/${id}`, cuerpo);
}
