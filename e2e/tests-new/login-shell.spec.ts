import { test, expect, Page } from '@playwright/test';

const TOKEN_KEY = 'ssi.token';
const THEME_KEY = 'ssi.theme';

const LEGACY_ON = [
  'usuarios', 'auditoria', 'catalogo', 'locales', 'inventario', 'ventas', 'cierre_caja',
  'reportes', 'medios_pago', 'historial_precios', 'importacion', 'compatibilidades',
];
const PROXIMOS = [
  'campos_personalizados', 'clientes', 'codigo_barras', 'ofertas',
  'proveedores_compras', 'variantes', 'vencimientos_lotes', 'venta_por_peso',
];

function config(o: { slug: string; nombre: string; rol: string; off?: string[]; localId?: number | null }) {
  const off = o.off ?? [];
  const modules: Record<string, boolean> = {};
  for (const m of LEGACY_ON) modules[m] = !off.includes(m);
  for (const m of PROXIMOS) modules[m] = false;
  return {
    tenant: { slug: o.slug, nombre: o.nombre },
    modules,
    usuario: { username: 'u', rol: o.rol, local_id: o.localId ?? null },
  };
}

const LEGACY_ROOT = config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'root' });
// Mismo template que la polleria real: sin inventario, historial de precios, importacion ni compatibilidades.
const POLLERIA = config({
  slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', localId: 1,
  off: ['inventario', 'historial_precios', 'importacion', 'compatibilidades'],
});

const json = (status: number, body: unknown) => ({
  status, contentType: 'application/json', body: JSON.stringify(body),
});

async function mockConfig(page: Page, cfg: unknown, status = 200) {
  await page.route('**/api/tenant/config', r => r.fulfill(json(status, cfg)));
  // B2b: root y gerente aterrizan en el Dashboard; respuestas vacias para no pegarle al backend.
  await page.route(/\/api\/ventas\/panel/, r => r.fulfill(json(200, {
    hoy: { total: '0.00', tickets: 0, promedio: '0.00' }, serie_7_dias: [], recientes: [],
  })));
  await page.route(/\/api\/ventas\/estadisticas\/generales/, r => r.fulfill(json(200, {
    total_productos: 0, productos_sin_stock: 0, productos_stock_bajo: 0,
    total_ventas_hoy: 0, monto_ventas_hoy: '0', por_local: [],
  })));
  await page.route(/\/api\/productos\//, r => r.fulfill(json(200, [])));
  await page.route(/\/api\/locales\//, r => r.fulfill(json(200, [])));
}

// Token ya guardado antes de que cargue la app (cada navegacion arranca de cero).
async function conSesion(page: Page) {
  await page.addInitScript(k => localStorage.setItem(k, 'fake-jwt'), TOKEN_KEY);
}

const link = (page: Page, texto: string) => page.locator('.sidebar a', { hasText: texto });

test.describe('B1: login y shell', () => {
  test('login exitoso: shell con el menu completo del legacy', async ({ page }) => {
    let cuerpo = '';
    await page.route('**/api/auth/login', r => {
      cuerpo = r.request().postData() ?? '';
      return r.fulfill(json(200, {
        access_token: 'fake-jwt', usuario: { username: 'root', rol: 'root', local_id: null },
      }));
    });
    await mockConfig(page, LEGACY_ROOT);

    await page.goto('/');
    await page.fill('input[name="negocio"]', ' MotoRepuesto ');
    await page.fill('input[name="username"]', 'root');
    await page.fill('input[name="password"]', 'x');
    await page.click('button[type="submit"]');

    await expect(page.locator('.shell')).toBeVisible();
    await expect(page).toHaveURL(/#\/panel/);
    await expect(page.locator('.breadcrumbs')).toHaveText('motorepuesto / Panel');
    for (const t of ['Ventas', 'Historial', 'Cierre de caja', 'Productos', 'Reportes', 'Locales', 'Usuarios']) {
      await expect(link(page, t)).toHaveCount(1);
    }
    expect(cuerpo).toContain('negocio=motorepuesto'); // se normaliza: trim + minusculas
    expect(await page.evaluate(k => localStorage.getItem(k), TOKEN_KEY)).toBe('fake-jwt');
  });

  test('credenciales incorrectas: muestra el error y sigue en login', async ({ page }) => {
    await page.route('**/api/auth/login', r =>
      r.fulfill(json(401, { detail: 'Negocio, usuario o contraseña incorrectos' })));

    await page.goto('/');
    await page.fill('input[name="negocio"]', 'motorepuesto');
    await page.fill('input[name="username"]', 'root');
    await page.fill('input[name="password"]', 'mal');
    await page.click('button[type="submit"]');

    await expect(page.locator('.error')).toHaveText('Negocio, usuario o contraseña incorrectos');
    await expect(page.locator('form.login-form')).toBeVisible();
    expect(await page.evaluate(k => localStorage.getItem(k), TOKEN_KEY)).toBeNull();
  });

  test('polleria: no ve Locales (sin inventario) y ve su nombre', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, POLLERIA);
    await page.goto('/');

    await expect(page.locator('.shell')).toBeVisible();
    await expect(page.locator('.brand-text strong')).toHaveText('Pollería Juan');
    for (const t of ['Ventas', 'Productos', 'Reportes', 'Usuarios']) {
      await expect(link(page, t)).toHaveCount(1);
    }
    await expect(link(page, 'Locales')).toHaveCount(0);
  });

  test('guard: la polleria entrando a #/locales vuelve al panel', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, POLLERIA);
    await page.goto('/#/locales');
    await expect(page).toHaveURL(/#\/panel/);
  });

  test('vendedor: aterriza en Ventas y no ve Productos, Reportes, Locales ni Usuarios', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'vendedor', localId: 1 }));
    await page.goto('/');

    await expect(page).toHaveURL(/#\/ventas/);
    for (const t of ['Ventas', 'Historial', 'Cierre de caja']) {
      await expect(link(page, t)).toHaveCount(1);
    }
    for (const t of ['Productos', 'Reportes', 'Locales', 'Usuarios']) {
      await expect(link(page, t)).toHaveCount(0);
    }
  });

  test('gerente: ve Productos, Reportes y Locales, pero no Usuarios', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'gerente' }));
    await page.goto('/');

    for (const t of ['Productos', 'Reportes', 'Locales']) {
      await expect(link(page, t)).toHaveCount(1);
    }
    await expect(link(page, 'Usuarios')).toHaveCount(0);
  });

  test('modo oscuro: alterna y persiste al recargar', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, LEGACY_ROOT);
    await page.goto('/');

    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
    await page.click('.theme-toggle');
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    expect(await page.evaluate(k => localStorage.getItem(k), THEME_KEY)).toBe('dark');

    await page.reload();
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  });

  test('logout: borra el token y vuelve al login', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, LEGACY_ROOT);
    await page.goto('/');
    await page.click('.logout');

    await expect(page).toHaveURL(/#\/login/);
    await expect(page.locator('form.login-form')).toBeVisible();
    expect(await page.evaluate(k => localStorage.getItem(k), TOKEN_KEY)).toBeNull();
  });

  test('token vencido (config 401): vuelve al login', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, { detail: 'Not authenticated' }, 401);
    await page.goto('/');

    await expect(page).toHaveURL(/#\/login/);
    await expect(page.locator('form.login-form')).toBeVisible();
    expect(await page.evaluate(k => localStorage.getItem(k), TOKEN_KEY)).toBeNull();
  });
});
