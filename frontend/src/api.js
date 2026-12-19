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
