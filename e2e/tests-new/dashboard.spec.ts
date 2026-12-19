import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig, TOKEN_KEY } from './helpers';

const SERIE = [
  ['2026-12-13', '0.00'], ['2026-12-14', '45000.00'], ['2026-12-15', '0.00'], ['2026-12-16', '12000.00'],
  ['2026-12-17', '30000.00'], ['2026-12-18', '0.00'], ['2026-12-19', '135750.00'],
].map(([fecha, total]) => ({ fecha, total, tickets: Number(total) > 0 ? 1 : 0 }));

const PANEL = {
  hoy: { total: '135750.00', tickets: 5, promedio: '27150.00' },
  serie_7_dias: SERIE,
  recientes: [
    { id: 1006, fecha: '2026-12-19', hora: '12:41', local_id: 1, local_nombre: 'Casa Central',
      vendedor_id: 3, vendedor_nombre: 'Lucas Pérez', total: '8950.00', anulada: false },
    { id: 1005, fecha: '2026-12-19', hora: '11:58', local_id: 2, local_nombre: 'Sucursal Norte',
      vendedor_id: 4, vendedor_nombre: 'Julieta Sosa', total: '12200.00', anulada: true },
  ],
};
const PANEL_LOCAL_1 = { ...PANEL, hoy: { total: '50000.00', tickets: 2, promedio: '25000.00' } };

const GENERALES = {
  total_productos: 120, productos_sin_stock: 3, productos_stock_bajo: 7,
  total_ventas_hoy: 5, monto_ventas_hoy: '135750.00', por_local: [],
};
const BAJOS = [
  { id: 1, nombre: 'Bujía NGK', marca: 'NGK', codigo_barras: null, stock: 4, stock_minimo: 10 },
  { id: 2, nombre: 'Cable de embrague', marca: null, codigo_barras: '779000111', stock: 0, stock_minimo: 3 },
  { id: 3, nombre: 'Filtro de aire', marca: 'Hiflo', codigo_barras: null, stock: 5, stock_minimo: 6 },
];
const LOCALES = [
  { id: 1, nombre: 'Casa Central', direccion: null, activo: true },
  { id: 2, nombre: 'Sucursal Norte', direccion: null, activo: true },
];

const ROOT_REPUESTOS = config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'root', nombreReal: 'Facundo' });
const ROOT_POLLERIA = config({
  slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan', localId: 1,
  off: ['inventario', 'historial_precios', 'importacion', 'compatibilidades'],
});

// Mockea los endpoints del Dashboard y devuelve cuantas veces se pidio cada uno.
async function mockDatos(page: Page, o: { locales?: unknown[]; panelStatus?: number } = {}) {
  const visitas = { panel: [] as Array<string | null>, generales: 0, bajos: 0 };
  await page.route(/\/api\/ventas\/panel/, r => {
    const local = new URL(r.request().url()).searchParams.get('local_id');
    visitas.panel.push(local);
    if (o.panelStatus && o.panelStatus !== 200) return r.fulfill(json(o.panelStatus, { detail: 'error' }));
    return r.fulfill(json(200, local === '1' ? PANEL_LOCAL_1 : PANEL));
  });
  await page.route(/\/api\/ventas\/estadisticas\/generales/, r => {
    visitas.generales++;
    return r.fulfill(json(200, GENERALES));
  });
  await page.route(/\/api\/productos\/\?stock_bajo=true/, r => {
    visitas.bajos++;
    return r.fulfill(json(200, BAJOS));
  });
  await page.route(/\/api\/locales\//, r => r.fulfill(json(200, o.locales ?? LOCALES)));
  return visitas;
}

const link = (page: Page, texto: string) => page.locator('.sidebar a', { hasText: texto });

test.describe('B2b: Dashboard', () => {
  test('repuestos: KPIs, grafico, "A reponer" ordenado, recientes y anuladas', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    await mockDatos(page);
    await page.goto('/#/panel');

    await expect(page.locator('.dash-header h1')).toContainText('Facundo');
    await expect(page.locator('.kpi-card')).toHaveCount(5);
    const valores = page.locator('.kpi-value');
    await expect(valores.nth(0)).toHaveText('$135.750,00');
    await expect(valores.nth(1)).toHaveText('5');
    await expect(valores.nth(2)).toHaveText('$27.150,00');
    await expect(valores.nth(3)).toHaveText('3 productos');
    await expect(valores.nth(4)).toHaveText('7 productos');

    await expect(page.locator('canvas')).toBeVisible();
    await expect.poll(() => page.locator('canvas').evaluate((c: HTMLCanvasElement) => c.width)).toBeGreaterThan(0);

    const reponer = page.locator('.reponer-list li.item');
    await expect(reponer).toHaveCount(3);
    await expect(reponer.first()).toContainText('Cable de embrague'); // stock 0: el mas urgente
    await expect(reponer.nth(1)).toContainText('Bujía NGK');

    await expect(page.locator('tr.reciente')).toHaveCount(2);
    await expect(page.locator('tr.reciente.anulada')).toHaveCount(1);
    await expect(page.locator('tr.reciente.anulada')).toContainText('#1005');
    await expect(page.locator('tr.reciente').first()).toContainText('Lucas Pérez');
  });

  test('polleria: sin tarjetas de stock y sin pedir el stock', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    const visitas = await mockDatos(page);
    await page.goto('/#/panel');

    await expect(page.locator('tr.reciente')).toHaveCount(2); // el panel ya cargo
    await expect(page.locator('.kpi-card')).toHaveCount(3);
    await expect(page.locator('.reponer-card')).toHaveCount(0);
    await expect(page.locator('canvas')).toBeVisible();
    expect(visitas.generales).toBe(0);
    expect(visitas.bajos).toBe(0);
  });

  test('vendedor: sin Panel en el menu y #/panel por URL directa va a Ventas', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'vendedor', localId: 1 }));
    await mockDatos(page);
    await page.goto('/#/panel');

    await expect(page).toHaveURL(/#\/ventas/);
    await expect(link(page, 'Panel')).toHaveCount(0);
    await expect(page.locator('.dashboard')).toHaveCount(0);
  });

  test('usuario sin ninguna seccion habilitada: aterriza en "Sin acceso" sin entrar en bucle', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, config({
      slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'vendedor', localId: 1, off: ['ventas'],
    }));
    await page.goto('/#/panel');

    await expect(page).toHaveURL(/#\/sin-acceso/);
    await expect(page.locator('.content h1')).toHaveText('Sin acceso');
    await expect(page.locator('.sidebar a')).toHaveCount(0);
  });

  test('selector de local: filtra las ventas y no vuelve a pedir el stock', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    const visitas = await mockDatos(page);
    await page.goto('/#/panel');

    await expect(page.locator('.kpi-value').first()).toHaveText('$135.750,00');
    const selector = page.locator('select.local-select');
    await expect(selector).toBeVisible();
    await selector.selectOption('1');

    await expect(page.locator('.kpi-value').first()).toHaveText('$50.000,00');
    expect(visitas.panel).toEqual([null, '1']);
    expect(visitas.generales).toBe(1);
    expect(visitas.bajos).toBe(1);
  });

  test('un solo local: no hay selector', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    await mockDatos(page, { locales: [LOCALES[0]] });
    await page.goto('/#/panel');

    await expect(page.locator('tr.reciente')).toHaveCount(2);
    await expect(page.locator('select.local-select')).toHaveCount(0);
  });

  test('Chart.js renderiza sin violaciones de CSP ni errores de pagina', async ({ page }) => {
    const problemas: string[] = [];
    page.on('console', m => {
      if (m.type() === 'error' && m.text().includes('Content Security Policy')) problemas.push(m.text());
    });
    page.on('pageerror', e => problemas.push(String(e)));

    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    await mockDatos(page);
    await page.goto('/#/panel');

    await expect(page.locator('canvas')).toBeVisible();
    await expect.poll(() => page.locator('canvas').evaluate((c: HTMLCanvasElement) => c.width)).toBeGreaterThan(0);
    expect(problemas, problemas.join(' | ')).toEqual([]);
  });

  test('modo oscuro: el grafico se redibuja sin errores y sin volver a pedir datos', async ({ page }) => {
    const errores: string[] = [];
    page.on('pageerror', e => errores.push(String(e)));

    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    const visitas = await mockDatos(page);
    await page.goto('/#/panel');
    await expect(page.locator('canvas')).toBeVisible();

    await page.click('.theme-toggle');
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
    await expect(page.locator('canvas')).toBeVisible();
    expect(errores).toEqual([]);
    expect(visitas.panel).toEqual([null]);
  });

  test('el panel responde 401: se cierra la sesion y vuelve al login', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    await mockDatos(page, { panelStatus: 401 });
    await page.goto('/#/panel');

    await expect(page).toHaveURL(/#\/login/);
    await expect(page.locator('form.login-form')).toBeVisible();
    expect(await page.evaluate(k => localStorage.getItem(k), TOKEN_KEY)).toBeNull();
  });
});
