import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig } from './helpers';

type U = {
  id: number; username: string; nombre_real: string | null; rol: string;
  local_id: number | null; activo: boolean; creado_en: string;
};
type Llamada = { metodo: string; ruta: string; body: any };

// username 'facundo': es "el usuario de la sesion" (la pantalla compara por username).
const ROOT = config({
  slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'root', nombreReal: 'Facundo', username: 'facundo',
});
const PRINCIPAL = { id: 5, nombre: 'Principal', direccion: null, activo: true };
const SUCURSAL = { id: 6, nombre: 'Sucursal', direccion: null, activo: true };

const u = (o: Partial<U> & { id: number; username: string }): U => ({
  nombre_real: null, rol: 'vendedor', local_id: 5, activo: true, creado_en: '2026-12-01T10:00:00-03:00', ...o,
});
const USUARIOS: U[] = [
  u({ id: 1, username: 'facundo', nombre_real: 'Facundo', rol: 'root', local_id: null }),
  u({ id: 2, username: 'marta', nombre_real: 'Marta Gómez', rol: 'gerente', local_id: 5 }),
  u({ id: 3, username: 'pedro', nombre_real: 'Pedro Ruiz', local_id: 5 }),
  u({ id: 4, username: 'lucia', nombre_real: 'Lucía Paz', local_id: 6 }),
  u({ id: 5, username: 'exempleado', activo: false }),
  u({ id: 6, username: 'jefe2', nombre_real: 'Otro Root', rol: 'root', local_id: null }),
];

// Backend simulado con estado. Devuelve las llamadas que no son GET para verificarlas.
async function mockUsuarios(page: Page) {
  const usuarios = USUARIOS.map(x => ({ ...x }));
  const llamadas: Llamada[] = [];
  let siguiente = 100;

  await page.route(/\/api\/locales\//, r => r.fulfill(json(200, [PRINCIPAL, SUCURSAL])));
  await page.route(/\/api\/usuarios\//, r => {
    const req = r.request();
    const ruta = new URL(req.url()).pathname.replace(/^\/api/, '');
    const metodo = req.method();
    const crudo = req.postData();
    const body = crudo ? JSON.parse(crudo) : null;
    if (metodo !== 'GET') llamadas.push({ metodo, ruta, body });

    if (metodo === 'GET' && ruta === '/usuarios/') return r.fulfill(json(200, usuarios));
    if (metodo === 'POST' && ruta === '/usuarios/') {
      const nuevo = u({
        id: siguiente++, username: body.username, nombre_real: body.nombre_real ?? null,
        rol: body.rol, local_id: body.local_id ?? null,
      });
      usuarios.push(nuevo);
      return r.fulfill(json(201, nuevo));
    }
    const m = ruta.match(/^\/usuarios\/(\d+)$/);
    if (metodo === 'PATCH' && m) {
      const x = usuarios.find(y => y.id === Number(m[1]))!;
      const { password: _omitida, ...resto } = body;
      Object.assign(x, resto);
      return r.fulfill(json(200, x));
    }
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });
  return { llamadas };
}

// Lo que no se mockea responde 404 (se registra primero: Playwright prioriza la ultima ruta).
async function preparar(page: Page, cfg: unknown) {
  await page.route('**/api/**', r => r.fulfill(json(404, { detail: 'sin mock' })));
  await conSesion(page);
  await mockConfig(page, cfg);
}

async function abrir(page: Page) {
  await preparar(page, ROOT);
  const m = await mockUsuarios(page);
  await page.goto('/#/usuarios');
  await expect(fila(page, 'marta')).toBeVisible();
  return m;
}

const fila = (page: Page, username: string) => page.locator(`tr.fila[data-username="${username}"]`);
const modal = (page: Page) => page.getByRole('dialog', { name: 'Datos de usuario' });

test('lista: oculta inactivos por defecto y filtra por rol y local', async ({ page }) => {
  await abrir(page);
  await expect(fila(page, 'marta')).toContainText('Gerente');
  await expect(fila(page, 'marta')).toContainText('Principal');
  await expect(fila(page, 'lucia')).toContainText('Sucursal');
  await expect(fila(page, 'exempleado')).toHaveCount(0);

  await page.getByLabel('Mostrar inactivos').check();
  await expect(fila(page, 'exempleado').getByText('Inactivo')).toBeVisible();
  await page.getByLabel('Mostrar inactivos').uncheck();
  await expect(fila(page, 'exempleado')).toHaveCount(0);

  await page.getByLabel('Filtrar por rol').selectOption('vendedor');
  await expect(fila(page, 'pedro')).toBeVisible();
  await expect(fila(page, 'lucia')).toBeVisible();
  await expect(fila(page, 'marta')).toHaveCount(0);
  await expect(fila(page, 'facundo')).toHaveCount(0);

  await page.getByLabel('Filtrar por rol').selectOption('');
  await page.getByLabel('Filtrar por local').selectOption('6');
  await expect(fila(page, 'lucia')).toBeVisible();
  await expect(fila(page, 'pedro')).toHaveCount(0);
});

test('crear: vendedor con local, contraseña y nombre', async ({ page }) => {
  const m = await abrir(page);
  await page.getByRole('button', { name: '+ Nuevo usuario' }).click();
  const dlg = modal(page);

  await dlg.getByLabel('Nombre de usuario').fill('carlos');
  await dlg.getByLabel('Nombre', { exact: true }).fill('Carlos Díaz');
  await dlg.getByLabel('Contraseña', { exact: true }).fill('clave-segura-1');
  await dlg.getByLabel('Local', { exact: true }).selectOption('6');
  await dlg.getByRole('button', { name: 'Crear usuario' }).click();

  await expect(dlg).toHaveCount(0);
  await expect(fila(page, 'carlos')).toContainText('Vendedor');
  await expect(fila(page, 'carlos')).toContainText('Sucursal');
  expect(m.llamadas).toEqual([{
    metodo: 'POST', ruta: '/usuarios/',
    body: { username: 'carlos', password: 'clave-segura-1', rol: 'vendedor', nombre_real: 'Carlos Díaz', local_id: 6 },
  }]);
});

test('editar: otro usuario manda solo los campos tocados', async ({ page }) => {
  const m = await abrir(page);
  await fila(page, 'marta').getByRole('button', { name: 'Editar' }).click();
  const dlg = modal(page);

  await expect(dlg.getByRole('button', { name: 'Guardar' })).toBeDisabled();
  await dlg.getByLabel('Rol', { exact: true }).selectOption('vendedor');
  await dlg.getByRole('button', { name: 'Guardar' }).click();

  await expect(dlg).toHaveCount(0);
  await expect(fila(page, 'marta')).toContainText('Vendedor');
  expect(m.llamadas).toEqual([{ metodo: 'PATCH', ruta: '/usuarios/2', body: { rol: 'vendedor' } }]);
});

test('editarse a uno mismo: sin contraseña, rol ni local; el PATCH lleva solo nombre_real', async ({ page }) => {
  const m = await abrir(page);
  const propia = fila(page, 'facundo');
  await expect(propia.getByRole('button', { name: 'Editar' })).toBeVisible();
  await expect(propia.getByRole('button', { name: 'Desactivar' })).toHaveCount(0);

  await propia.getByRole('button', { name: 'Editar' }).click();
  const dlg = modal(page);
  await expect(dlg.getByLabel('Contraseña')).toHaveCount(0);
  await expect(dlg.getByLabel('Rol', { exact: true })).toHaveCount(0);
  await expect(dlg.getByLabel('Local', { exact: true })).toHaveCount(0);
  await expect(dlg.getByText('Para cambiar tu contraseña usá el botón')).toBeVisible();

  await dlg.getByLabel('Nombre', { exact: true }).fill('Facundo S.');
  await dlg.getByRole('button', { name: 'Guardar' }).click();

  await expect(dlg).toHaveCount(0);
  expect(m.llamadas).toEqual([{ metodo: 'PATCH', ruta: '/usuarios/1', body: { nombre_real: 'Facundo S.' } }]);
});

for (const rol of ['gerente', 'vendedor']) {
  test(`${rol}: no ve el menú Usuarios y la ruta lo redirige`, async ({ page }) => {
    await preparar(page, config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol }));
    await page.goto('/#/usuarios');
    await expect(page).not.toHaveURL(/#\/usuarios/);
    await expect(page.getByRole('link', { name: 'Usuarios' })).toHaveCount(0);
  });
}

test('crear: un vendedor sin local no se puede guardar', async ({ page }) => {
  const m = await abrir(page);
  await page.getByRole('button', { name: '+ Nuevo usuario' }).click();
  const dlg = modal(page);

  await dlg.getByLabel('Nombre de usuario').fill('nuevo');
  await dlg.getByLabel('Contraseña', { exact: true }).fill('clave-segura-1');
  await expect(dlg.getByText('Local requerido para vendedor.')).toBeVisible();
  await expect(dlg.getByRole('button', { name: 'Crear usuario' })).toBeDisabled();

  await dlg.getByLabel('Local', { exact: true }).selectOption('5');
  await expect(dlg.getByText('Local requerido para vendedor.')).toHaveCount(0);
  await expect(dlg.getByRole('button', { name: 'Crear usuario' })).toBeEnabled();
  expect(m.llamadas).toEqual([]);
});

test('otro root: se ve pero sin Editar ni Desactivar', async ({ page }) => {
  await abrir(page);
  const otro = fila(page, 'jefe2');
  await expect(otro).toContainText('Root');
  await expect(otro.getByRole('button', { name: 'Editar' })).toHaveCount(0);
  await expect(otro.getByRole('button', { name: 'Desactivar' })).toHaveCount(0);
  await expect(otro.getByRole('button', { name: 'Reactivar' })).toHaveCount(0);
});

test('desactivar y reactivar: PATCH solo con activo', async ({ page }) => {
  const m = await abrir(page);
  await fila(page, 'pedro').getByRole('button', { name: 'Desactivar' }).click();
  const conf = page.getByRole('alertdialog', { name: 'Confirmar cambio' });
  await expect(conf).toContainText('pedro');
  await conf.getByRole('button', { name: 'Desactivar' }).click();

  await expect(conf).toHaveCount(0);
  await expect(fila(page, 'pedro')).toHaveCount(0);

  await page.getByLabel('Mostrar inactivos').check();
  await expect(fila(page, 'pedro').getByText('Inactivo')).toBeVisible();
  await fila(page, 'pedro').getByRole('button', { name: 'Reactivar' }).click();
  await conf.getByRole('button', { name: 'Reactivar' }).click();

  await expect(conf).toHaveCount(0);
  await expect(fila(page, 'pedro').getByText('Inactivo')).toBeHidden();
  expect(m.llamadas).toEqual([
    { metodo: 'PATCH', ruta: '/usuarios/3', body: { activo: false } },
    { metodo: 'PATCH', ruta: '/usuarios/3', body: { activo: true } },
  ]);
});
