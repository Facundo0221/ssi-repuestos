import { getItem } from './storage.js';

const API = '/api';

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
  if (res.status === 401) throw new Error('Sesión vencida');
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
