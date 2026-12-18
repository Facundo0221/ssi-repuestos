import { test, expect, Page } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';

const USUARIO = { id: 1, username: 'admin', nombre_real: 'Admin', rol: 'root', local_id: null };

const MODULOS_POLLERIA = {
  usuarios: true, auditoria: true, catalogo: true, locales: true, inventario: false,
  ventas: true, cierre_caja: true, reportes: true, medios_pago: true,
  historial_precios: false, importacion: false, compatibilidades: false,
};

const json = (status: number, body: unknown) => ({
  status, contentType: 'application/json', body: JSON.stringify(body),
});

async function mockApi(page: Page, config: { status: number; body?: unknown }) {
  // Todo lo que no sea localhost (fuentes, CDNs) se aborta: sin red externa el
  // evento `load` nunca llega y el test no debe depender de internet.
  const propio = new URL(test.info().project.use.baseURL as string).hostname;
  await page.route(url => ![propio, 'localhost', '127.0.0.1'].includes(url.hostname), r => r.abort());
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

const TODOS_ON = Object.fromEntries(Object.keys(MODULOS_POLLERIA).map(k => [k, true]));

async function mockConfig(page: Page, modules: Record<string, boolean>) {
  await mockApi(page, {
    status: 200,
    body: { tenant: { slug: 'pollo-juan', nombre: 'Polleria Juan' }, modules, usuario: USUARIO },
  });
}

test.describe('A.2 - campos internos y nombre del negocio', () => {
  test('polleria: sin campos de moto ni de stock, y con su nombre', async ({ page }) => {
    await mockConfig(page, MODULOS_POLLERIA);
    await login(page);
    // Los campos estan en un modal cerrado: se verifica la clase, no la visibilidad.
    await expect(page.locator('[data-module="compatibilidades"]').first()).toHaveClass(/module-hidden/);
    await expect(page.locator('[data-module="inventario"]').first()).toHaveClass(/module-hidden/);
    await expect(page.locator('[data-tenant-nombre]').first()).toHaveText('Polleria Juan');
    await expect(page).toHaveTitle(/Polleria Juan/);
  });

  test('repuestos (todo ON): no se oculta nada', async ({ page }) => {
    await mockConfig(page, TODOS_ON);
    await login(page);
    // El nombre se aplica en el mismo tick que la visibilidad: esperarlo evita un falso positivo.
    await expect(page.locator('[data-tenant-nombre]').first()).toHaveText('Polleria Juan');
    await expect(page.locator('.module-hidden')).toHaveCount(0);
  });
});

const PRODUCTO = {
  id: 1, nombre: 'Pollo entero', descripcion: null, precio: 3500, precio_oferta: null,
  margen_individual: null, unidad: 'kg', imagen_url: null, codigo_barras: null,
  stock: 0, stock_minimo: 0, moto_110: false, moto_150: false, moto_200: false,
  marca: null, medida: null, activo: true,
};

// Los 12 modulos que el legacy (motorepuesto) tiene ON. Gatear con cualquier otro oculta
// un campo que hoy funciona en ese cliente.
const LEGACY_ON = [
  'usuarios', 'auditoria', 'catalogo', 'locales', 'inventario', 'ventas', 'cierre_caja',
  'reportes', 'medios_pago', 'historial_precios', 'importacion', 'compatibilidades',
];

test.describe('A.2 parte 2 - tablas, botones y red de seguridad', () => {
  test('polleria: la tabla de productos conserva sus columnas alineadas', async ({ page }) => {
    await mockConfig(page, MODULOS_POLLERIA);
    await page.route('**/api/productos**', r => r.fulfill(json(200, [PRODUCTO])));
    await login(page);
    await page.click('#nav-productos');
    const fila = page.locator('#p-tbody tr').first();
    // Sin Stock, Min. ni Motos: quedan Img, Producto, Codigo, Precio y Acciones (5).
    await expect(fila.locator('td:visible')).toHaveCount(5);
    await expect(page.locator('table:has(#p-tbody) thead th:visible')).toHaveCount(5);
    await expect(fila.locator('button[data-module="inventario"]').first()).toHaveClass(/module-hidden/);
  });

  test('polleria: sin botones de importar ni margen, ni tarjeta de stock bajo', async ({ page }) => {
    await mockConfig(page, MODULOS_POLLERIA);
    await login(page);
    await expect(page.locator('#stock-alerta')).toHaveClass(/module-hidden/);
    await page.click('#nav-productos');
    await expect(page.locator('button[data-module="importacion"]').first()).toHaveClass(/module-hidden/);
    await expect(page.locator('button[data-module="historial_precios"]').first()).toHaveClass(/module-hidden/);
  });

  test('repuestos (todo ON): la tabla mantiene las 8 columnas', async ({ page }) => {
    await mockConfig(page, TODOS_ON);
    await page.route('**/api/productos**', r => r.fulfill(json(200, [PRODUCTO])));
    await login(page);
    await page.click('#nav-productos');
    const fila = page.locator('#p-tbody tr').first();
    await expect(fila.locator('td:visible')).toHaveCount(8);
    await expect(page.locator('table:has(#p-tbody) thead th:visible')).toHaveCount(8);
  });

  test('red de seguridad: data-module solo usa modulos que el legacy tiene ON', async () => {
    const html = fs.readFileSync(path.join(__dirname, '../../frontend/dashboard4.html'), 'utf-8');
    const usados = new Set<string>();
    for (const m of html.matchAll(/data-module="([^"]*)"/g)) {
      m[1].split(',').map(s => s.trim()).filter(Boolean).forEach(x => usados.add(x));
    }
    expect(usados.size).toBeGreaterThan(0);
    const malos = [...usados].filter(x => !LEGACY_ON.includes(x));
    expect(malos, 'data-module con un modulo OFF en el legacy ocultaria un campo que hoy funciona').toEqual([]);
  });
});
