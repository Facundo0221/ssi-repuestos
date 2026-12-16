import { test, expect, Page } from '@playwright/test';

const USUARIO = { id: 1, username: 'admin', nombre_real: 'Admin', rol: 'root', local_id: null };

const MODULOS_POLLERIA = {
  usuarios: true, auditoria: true, catalogo: true, locales: false, inventario: false,
  ventas: true, cierre_caja: true, reportes: true, medios_pago: false,
  historial_precios: true, importacion: false, compatibilidades: false,
};

const json = (status: number, body: unknown) => ({
  status, contentType: 'application/json', body: JSON.stringify(body),
});

async function mockApi(page: Page, config: { status: number; body?: unknown }) {
  // Todo lo que no sea localhost (fuentes, CDNs) se aborta: sin red externa el
  // evento `load` nunca llega y el test no debe depender de internet.
  await page.route(url => !['localhost', '127.0.0.1'].includes(url.hostname), r => r.abort());
  // Playwright prioriza la ultima ruta registrada: el catch-all va primero.
  await page.route('**/api/**', r => r.fulfill(json(200, [])));
  await page.route('**/api/auth/login', r => r.fulfill(json(200, { access_token: 'fake-jwt', usuario: USUARIO })));
  await page.route('**/api/auth/me', r => r.fulfill(json(200, USUARIO)));
  await page.route('**/api/tenant/config', r => r.fulfill(json(config.status, config.body ?? {})));
}

async function login(page: Page) {
  await page.goto('/dashboard4.html', { waitUntil: 'domcontentloaded' });
  await page.fill('#l-negocio', 'pollo-juan');
  await page.fill('#l-user', 'admin');
  await page.fill('#l-pass', 'cualquiera');
  await page.click('#login-wall button.btn-primary');
  await expect(page.locator('#login-wall')).toBeHidden();
}

test.describe('Track A - menu adaptativo por modulos', () => {
  test('polleria (sin inventario) no ve "Locales & Stock"', async ({ page }) => {
    await mockApi(page, {
      status: 200,
      body: {
        tenant: { slug: 'pollo-juan', nombre: 'Polleria Juan' },
        modules: MODULOS_POLLERIA,
        usuario: USUARIO,
      },
    });
    await login(page);
    await expect(page.locator('#nav-ventas')).toBeVisible();
    await expect(page.locator('#nav-productos')).toBeVisible();
    await expect(page.locator('#nav-usuarios')).toBeVisible();
    await expect(page.locator('#nav-locales')).toBeHidden();
  });

  test('si /tenant/config falla (500) se muestra todo (fail-open)', async ({ page }) => {
    await mockApi(page, { status: 500, body: { detail: 'boom' } });
    await login(page);
    await expect(page.locator('#nav-ventas')).toBeVisible();
    await expect(page.locator('#nav-locales')).toBeVisible();
  });
});
