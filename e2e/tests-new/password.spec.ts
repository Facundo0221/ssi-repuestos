import { test, expect, Page } from '@playwright/test';
import { config, conSesion, json, mockConfig, TOKEN_KEY } from './helpers';

const CFG = config({ slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan', localId: 1 });
const ACTUAL = 'clave-vieja-123';
const NUEVA = 'clave-nueva-456';

// /usuarios es una seccion en construccion: no dispara pedidos al backend.
async function abrirModal(page: Page) {
  await conSesion(page);
  await mockConfig(page, CFG);
  await page.goto('/#/usuarios');
  await page.getByRole('button', { name: 'Contraseña', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
}

async function completar(page: Page, actual: string, nueva: string, confirmar: string) {
  await page.getByLabel('Contraseña actual', { exact: true }).fill(actual);
  await page.getByLabel('Contraseña nueva', { exact: true }).fill(nueva);
  await page.getByLabel('Confirmar contraseña', { exact: true }).fill(confirmar);
}

const enviar = (page: Page) =>
  page.getByRole('button', { name: 'Cambiar contraseña', exact: true }).click();

const token = (page: Page) => page.evaluate(k => localStorage.getItem(k), TOKEN_KEY);

test('cambia la contraseña, guarda el token nuevo y muestra la confirmación', async ({ page }) => {
  let cuerpo: unknown = null;
  await page.route('**/api/auth/change-password', async r => {
    cuerpo = r.request().postDataJSON();
    await r.fulfill(json(200, { access_token: 'jwt-nuevo', token_type: 'bearer', usuario: CFG.usuario }));
  });
  await abrirModal(page);
  await completar(page, ACTUAL, NUEVA, NUEVA);
  await enviar(page);

  await expect(page.getByText('Contraseña actualizada')).toBeVisible();
  expect(cuerpo).toEqual({ password_actual: ACTUAL, password_nueva: NUEVA });
  expect(await token(page)).toBe('jwt-nuevo');

  await page.getByRole('button', { name: 'Listo' }).click();
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Salir' })).toBeVisible(); // la sesión sigue
});

test('contraseña actual incorrecta: muestra el error, deja el modal abierto y no cierra la sesión', async ({ page }) => {
  await page.route('**/api/auth/change-password', r =>
    r.fulfill(json(400, { detail: 'La contraseña actual es incorrecta' })));
  await abrirModal(page);
  await completar(page, 'otra-cosa-999', NUEVA, NUEVA);
  await enviar(page);

  await expect(page.getByText('La contraseña actual es incorrecta')).toBeVisible();
  await expect(page.getByRole('dialog')).toBeVisible();
  expect(await token(page)).toBe('fake-jwt');
});

test('validaciones de cliente: no se envía nada al backend', async ({ page }) => {
  let pedidos = 0;
  await page.route('**/api/auth/change-password', r => { pedidos += 1; return r.fulfill(json(200, {})); });
  await abrirModal(page);

  await completar(page, ACTUAL, 'corta', 'corta');
  await enviar(page);
  await expect(page.getByText(/al menos 8 caracteres/)).toBeVisible();

  await completar(page, ACTUAL, ACTUAL, ACTUAL);
  await enviar(page);
  await expect(page.getByText('debe ser distinta de la actual')).toBeVisible();

  await completar(page, ACTUAL, NUEVA, NUEVA + 'x');
  await enviar(page);
  await expect(page.getByText('La confirmación no coincide')).toBeVisible();

  expect(pedidos).toBe(0);
});

test('un 401 cierra la sesión y no deja el modal abierto', async ({ page }) => {
  await page.route('**/api/auth/change-password', r =>
    r.fulfill(json(401, { detail: 'Token inválido o expirado' })));
  await abrirModal(page);
  await completar(page, ACTUAL, NUEVA, NUEVA);
  await enviar(page);

  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Salir' })).toHaveCount(0);
  await expect.poll(() => token(page)).toBeNull();
});
