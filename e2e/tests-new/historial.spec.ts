import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig } from './helpers';

type Fila = Record<string, any>;
type Llamada = { metodo: string; ruta: string; query: URLSearchParams; body: any };

const OFF_POLLERIA = ['inventario', 'historial_precios', 'importacion', 'compatibilidades'];
const ROOT = config({ slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan', off: OFF_POLLERIA });
const VENDEDOR = config({
  slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'vendedor', nombreReal: 'Ana', localId: 5,
  off: [...OFF_POLLERIA, 'medios_pago'],
});

const PRINCIPAL = { id: 5, nombre: 'Principal', direccion: null, activo: true };
const SUCURSAL = { id: 6, nombre: 'Sucursal', direccion: null, activo: true };

const hoy = () => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/Argentina/Buenos_Aires', year: 'numeric', month: '2-digit', day: '2-digit',
}).format(new Date());

function venta(v: Fila): Fila {
  return {
    local_id: 5, usuario_id: 1, total: '1000.00', notas: null, medio_pago: null, anulada: false,
    anulada_motivo: null, anulada_en: null, creado_en: '2026-12-24T15:20:00-03:00',
    local_nombre: 'Principal', vendedor_nombre: 'Juan', items: [], ...v,
  };
}

const V12 = venta({
  id: 12, total: '6075.00', medio_pago: 'qr', notas: 'Retira a las 20',
  items: [
    { id: 1, producto_id: 1, producto_nombre: 'Pollo entero', cantidad: '1.350', precio_unitario: '4500.00', subtotal: '6075.00' },
    { id: 2, producto_id: 9, producto_nombre: null, cantidad: '2.000', precio_unitario: '0.00', subtotal: '0.00' },
  ],
});
const V11 = venta({ id: 11, total: '1800.00', medio_pago: null });
const V10 = venta({
  id: 10, total: '500.00', medio_pago: 'efectivo', anulada: true, anulada_motivo: 'Error de carga',
  anulada_en: '2026-12-24T16:00:00-03:00',
  items: [{ id: 3, producto_id: 2, producto_nombre: 'Alitas', cantidad: '1.000', precio_unitario: '500.00', subtotal: '500.00' }],
});

// Backend simulado con estado: guarda las consultas y deja anular ventas.
async function mockHistorial(page: Page, o: {
  locales?: any[]; ventas?: Fila[];
  lista?: (q: URLSearchParams, local: number) => Fila[] | null;
  anular?: (id: number, body: any) => { status: number; body: unknown } | null;
}) {
  const ventas = (o.ventas ?? [V12, V11, V10]).map(v => ({ ...v }));
  const llamadas: Llamada[] = [];

  await page.route(/\/api\/locales\//, r => r.fulfill(json(200, o.locales ?? [PRINCIPAL])));
  await page.route(/\/api\/ventas\/local\/\d+/, r => {
    const req = r.request();
    const url = new URL(req.url());
    const ruta = url.pathname.replace(/^\/api/, '');
    const crudo = req.postData();
    const body = crudo ? JSON.parse(crudo) : null;
    llamadas.push({ metodo: req.method(), ruta, query: url.searchParams, body });

    const anular = ruta.match(/^\/ventas\/local\/(\d+)\/(\d+)\/anular$/);
    if (req.method() === 'POST' && anular) {
      const id = Number(anular[2]);
      const custom = o.anular ? o.anular(id, body) : null;
      if (custom) return r.fulfill(json(custom.status, custom.body));
      const v = ventas.find(x => x.id === id)!;
      v.anulada = true;
      v.anulada_motivo = body?.motivo ?? null;
      v.anulada_en = '2026-12-24T18:30:00';
      return r.fulfill(json(200, v));
    }
    const lista = ruta.match(/^\/ventas\/local\/(\d+)$/);
    if (req.method() === 'GET' && lista) {
      const local = Number(lista[1]);
      const custom = o.lista ? o.lista(url.searchParams, local) : null;
      if (custom) return r.fulfill(json(200, custom));
      const ver = url.searchParams.get('incluir_anuladas') === 'true';
      return r.fulfill(json(200, ventas.filter(v => ver || !v.anulada)));
    }
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });
  return {
    llamadas,
    listados: () => llamadas.filter(l => l.metodo === 'GET'),
    ultimo: () => llamadas.filter(l => l.metodo === 'GET').slice(-1)[0],
  };
}

const filas = (page: Page) => page.locator('tr.fila');

test.describe('B5b: historial de ventas', () => {
  test('lista del dia con columnas, sidebar con cierre de caja y sin errores de CSP', async ({ page }) => {
    const problemas: string[] = [];
    page.on('console', m => {
      const t = m.text();
      if ((m.type() === 'error' || m.type() === 'warning') &&
          (t.includes('Content Security Policy') || t.includes('Alpine Expression'))) problemas.push(t);
    });
    page.on('pageerror', e => problemas.push(String(e)));

    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockHistorial(page, {});
    await page.goto('/#/historial');

    await expect(filas(page)).toHaveCount(2); // la anulada no viene por defecto
    await expect(page.locator('.historial-table thead')).toContainText('Medio de pago');
    await expect(filas(page).first()).toContainText('#12');
    await expect(filas(page).first()).toContainText('15:20');
    await expect(filas(page).first()).toContainText('Juan');
    await expect(filas(page).first()).toContainText('QR');
    await expect(filas(page).first()).toContainText('6.075,00');
    await expect(filas(page).nth(1)).toContainText('Sin especificar');
    await expect(page.locator('.historial')).toContainText('Local: Principal');
    await expect(page.locator('.sidebar a', { hasText: 'Cierre de caja' })).toHaveCount(1);

    const q = api.ultimo().query;
    expect(api.ultimo().ruta).toBe('/ventas/local/5');
    expect(q.get('fecha_desde')).toBe(hoy());
    expect(q.get('fecha_hasta')).toBe(hoy());
    expect(q.get('limit')).toBe('200');
    expect(q.get('incluir_anuladas')).toBeNull();
    expect(problemas).toEqual([]);
  });

  test('detalle: se despliega con productos y se pliega', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    await mockHistorial(page, {});
    await page.goto('/#/historial');

    const detalle = page.locator('tr.fila-detalle').first();
    await expect(detalle).toBeHidden();
    await page.getByRole('button', { name: 'Ver detalle de la venta 12' }).click();
    await expect(detalle).toBeVisible();
    await expect(detalle).toContainText('Pollo entero');
    await expect(detalle).toContainText('1,35');
    await expect(detalle).toContainText('4.500,00');
    await expect(detalle).toContainText('6.075,00');
    await expect(detalle).toContainText('Producto #9'); // producto sin nombre
    await expect(detalle).toContainText('Notas: Retira a las 20');

    await page.getByRole('button', { name: 'Ocultar detalle de la venta 12' }).click();
    await expect(detalle).toBeHidden();
  });

  test('filtros: fechas y ver anuladas vuelven a consultar con los parametros', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockHistorial(page, {
      lista: (q) => (q.get('fecha_desde') === '2026-01-01' ? [] : null),
    });
    await page.goto('/#/historial');
    await expect(filas(page)).toHaveCount(2);

    await page.getByLabel('Desde').fill('2026-12-01');
    await page.getByLabel('Hasta').fill('2026-12-20');
    await expect.poll(() => api.ultimo().query.get('fecha_desde')).toBe('2026-12-01');
    expect(api.ultimo().query.get('fecha_hasta')).toBe('2026-12-20');

    await page.getByLabel('Ver anuladas').check();
    await expect.poll(() => api.ultimo().query.get('incluir_anuladas')).toBe('true');
    await expect(filas(page)).toHaveCount(3);
    await expect(page.locator('tr.fila', { hasText: '#10' })).toHaveClass(/fila-anulada/);
    await expect(page.locator('tr.fila', { hasText: '#10' }).getByRole('button', { name: /^Anular/ })).toHaveCount(0);
    await page.getByRole('button', { name: 'Ver detalle de la venta 10' }).click();
    const anulacion = page.locator('tr.fila-detalle', { hasText: 'Alitas' }).locator('.detalle-anulacion');
    await expect(anulacion).toContainText('Anulada el 24/12/2026');
    await expect(anulacion).toContainText('Motivo: Error de carga');

    await page.getByLabel('Desde').fill('2026-01-01');
    await expect(page.getByText('Sin ventas en el rango seleccionado.')).toBeVisible();
  });

  test('anular: modal con motivo, POST y la lista se actualiza', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockHistorial(page, {});
    await page.goto('/#/historial');
    await expect(filas(page)).toHaveCount(2);

    await page.getByRole('button', { name: 'Anular venta 12' }).click();
    const modal = page.locator('.modal');
    await expect(modal).toContainText('Anular venta #12');
    await expect(modal).not.toContainText('stock'); // inventario OFF en la polleria
    await modal.getByLabel('Motivo (opcional)').fill('Error de carga');
    await modal.getByRole('button', { name: 'Anular venta', exact: true }).click();

    await expect(page.locator('.modal')).toHaveCount(0);
    await expect(page.getByRole('status')).toContainText('Venta #12 anulada.');
    await expect(filas(page)).toHaveCount(1);
    const posts = api.llamadas.filter(l => l.metodo === 'POST');
    expect(posts).toEqual([{
      metodo: 'POST', ruta: '/ventas/local/5/12/anular', query: expect.anything(), body: { motivo: 'Error de carga' },
    }]);
  });

  test('anular con error 400: se ve en el modal y la lista queda igual', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockHistorial(page, {
      anular: () => ({ status: 400, body: { detail: 'La venta ya está anulada' } }),
    });
    await page.goto('/#/historial');
    await expect(filas(page)).toHaveCount(2);
    const antes = api.listados().length;

    await page.getByRole('button', { name: 'Anular venta 12' }).click();
    await page.locator('.modal').getByRole('button', { name: 'Anular venta', exact: true }).click();

    await expect(page.locator('.modal')).toContainText('La venta ya está anulada');
    await expect(filas(page)).toHaveCount(2);
    expect(api.listados().length).toBe(antes);
    const posts = api.llamadas.filter(l => l.metodo === 'POST');
    expect(posts).toHaveLength(1);
    expect(posts[0].body).toEqual({}); // sin motivo se manda {}

    await page.locator('.modal').getByRole('button', { name: 'Cancelar' }).click();
    await expect(page.locator('.modal')).toHaveCount(0);
  });

  test('vendedor: local fijo, sin selector, sin Anular y sin medio de pago si el modulo esta OFF', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, VENDEDOR);
    const api = await mockHistorial(page, { locales: [PRINCIPAL, SUCURSAL] });
    await page.goto('/#/historial');

    await expect(filas(page)).toHaveCount(2);
    await expect(page.locator('.historial')).toContainText('Local: Principal');
    await expect(page.getByLabel('Local', { exact: true })).toHaveCount(0);
    await expect(page.getByRole('button', { name: /^Anular/ })).toHaveCount(0);
    await expect(page.locator('.historial-table thead')).not.toContainText('Medio de pago');
    await expect(page.locator('.sidebar a', { hasText: 'Cierre de caja' })).toHaveCount(0);
    expect(api.ultimo().ruta).toBe('/ventas/local/5');
  });

  test('root con dos locales: el selector cambia el local consultado', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockHistorial(page, {
      locales: [PRINCIPAL, SUCURSAL],
      lista: (_q, local) => (local === 6 ? [venta({ id: 30, local_id: 6, total: '900.00', vendedor_nombre: 'Luis' })] : null),
    });
    await page.goto('/#/historial');
    await expect(filas(page)).toHaveCount(2);

    await page.getByLabel('Local', { exact: true }).selectOption({ label: 'Sucursal' });
    await expect(filas(page)).toHaveCount(1);
    await expect(filas(page).first()).toContainText('Luis');
    expect(api.ultimo().ruta).toBe('/ventas/local/6');
  });

  test('tope de 200: aviso visible y se va cuando entran menos', async ({ page }) => {
    const muchas = Array.from({ length: 200 }, (_, i) => venta({ id: 1000 - i }));
    await conSesion(page);
    await mockConfig(page, ROOT);
    await mockHistorial(page, {
      lista: (q) => (q.get('fecha_desde') === '2026-12-01' ? muchas.slice(0, 199) : muchas),
    });
    await page.goto('/#/historial');

    await expect(filas(page)).toHaveCount(200);
    await expect(page.locator('.aviso-tope')).toContainText('Mostrando las últimas 200 ventas');

    await page.getByLabel('Desde').fill('2026-12-01');
    await expect(filas(page)).toHaveCount(199);
    await expect(page.locator('.aviso-tope')).toBeHidden();
  });
});
