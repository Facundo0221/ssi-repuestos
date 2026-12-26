import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig } from './helpers';

type Fila = Record<string, any>;

const OFF_POLLERIA = ['inventario', 'historial_precios', 'importacion', 'compatibilidades'];
const ROOT = config({ slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan', off: OFF_POLLERIA });
const ROOT_SIN_MEDIOS = config({
  slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan', off: [...OFF_POLLERIA, 'medios_pago'],
});
const VENDEDOR = config({
  slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'vendedor', nombreReal: 'Ana', localId: 5, off: OFF_POLLERIA,
});

const PRINCIPAL = { id: 5, nombre: 'Principal', direccion: null, activo: true };
const SUCURSAL = { id: 6, nombre: 'Sucursal', direccion: null, activo: true };

const hoy = () => new Intl.DateTimeFormat('en-CA', {
  timeZone: 'America/Argentina/Buenos_Aires', year: 'numeric', month: '2-digit', day: '2-digit',
}).format(new Date());

// Mismo shape que CierreCaja del backend. Los vendedores vienen desordenados a proposito.
function cierre(o: Fila = {}): Fila {
  return {
    fecha: hoy(), local_id: 5, local_nombre: 'Principal',
    total_ventas: 3, monto_total: '9675.00', ventas_anuladas: 1,
    por_vendedor: [
      { usuario_id: 2, username: 'luis', nombre_real: 'Luis', cantidad_ventas: 2, monto_total: '3600.00' },
      { usuario_id: 1, username: 'ana', nombre_real: 'Ana', cantidad_ventas: 1, monto_total: '6075.00' },
    ],
    por_medio_pago: [
      { medio_pago: 'qr', cantidad_ventas: 1, monto_total: '6075.00' },
      { medio_pago: 'efectivo', cantidad_ventas: 1, monto_total: '3000.00' },
      { medio_pago: 'sin_especificar', cantidad_ventas: 1, monto_total: '600.00' },
    ],
    ...o,
  };
}

async function mockCierre(page: Page, o: {
  locales?: any[]; respuesta?: (q: URLSearchParams, intento: number) => { status: number; body: unknown } | null;
}) {
  const consultas: URLSearchParams[] = [];
  await page.route(/\/api\/locales\//, r => r.fulfill(json(200, o.locales ?? [PRINCIPAL])));
  await page.route(/\/api\/ventas\/cierre-caja/, r => {
    const q = new URL(r.request().url()).searchParams;
    consultas.push(q);
    const custom = o.respuesta ? o.respuesta(q, consultas.length) : null;
    if (custom) return r.fulfill(json(custom.status, custom.body));
    return r.fulfill(json(200, cierre({ fecha: q.get('fecha'), local_id: Number(q.get('local_id')) })));
  });
  return { consultas, ultima: () => consultas[consultas.length - 1] };
}

const tarjeta = (page: Page, etiqueta: string) => page.locator('.cierre-card', { hasText: etiqueta });

test.describe('B6b: cierre de caja', () => {
  test('totales, tarjeta de anuladas aparte y las dos tablas ordenadas', async ({ page }) => {
    const problemas: string[] = [];
    page.on('console', m => {
      const t = m.text();
      if ((m.type() === 'error' || m.type() === 'warning') &&
          (t.includes('Content Security Policy') || t.includes('Alpine Expression'))) problemas.push(t);
    });
    page.on('pageerror', e => problemas.push(String(e)));

    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockCierre(page, {});
    await page.goto('/#/cierre-caja');

    await expect(tarjeta(page, 'Total vendido')).toContainText('9.675,00');
    await expect(tarjeta(page, 'Ventas')).toContainText('3');
    await expect(tarjeta(page, 'Ticket promedio')).toContainText('3.225,00');
    await expect(tarjeta(page, 'Anuladas')).toContainText('1');
    await expect(tarjeta(page, 'Anuladas')).toContainText('No suman al total');
    await expect(page.locator('.cierre')).toContainText('Local: Principal');

    const vendedores = page.getByRole('table', { name: 'Ventas por vendedor' }).locator('tbody tr');
    await expect(vendedores).toHaveCount(2);
    await expect(vendedores.first()).toContainText('Ana'); // el de mayor total primero
    await expect(vendedores.first()).toContainText('6.075,00');
    await expect(vendedores.nth(1)).toContainText('Luis');

    const medios = page.getByRole('table', { name: 'Ventas por medio de pago' }).locator('tbody tr');
    await expect(medios).toHaveCount(3);
    await expect(medios.first()).toContainText('QR');
    await expect(medios.nth(2)).toContainText('Sin especificar');

    expect(api.ultima().get('local_id')).toBe('5');
    expect(api.ultima().get('fecha')).toBe(hoy()); // se manda siempre explicita
    expect(problemas).toEqual([]);
  });

  test('cambiar la fecha vuelve a consultar y sin ventas oculta las tablas', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockCierre(page, {
      respuesta: (q) => (q.get('fecha') === '2026-12-01'
        ? { status: 200, body: cierre({ fecha: '2026-12-01', total_ventas: 0, monto_total: '0.00', ventas_anuladas: 0, por_vendedor: [], por_medio_pago: [] }) }
        : null),
    });
    await page.goto('/#/cierre-caja');
    await expect(tarjeta(page, 'Total vendido')).toContainText('9.675,00');

    await page.getByLabel('Fecha').fill('2026-12-01');
    await expect.poll(() => api.ultima().get('fecha')).toBe('2026-12-01');
    await expect(page.getByText('Sin ventas en esta fecha.')).toBeVisible();
    await expect(tarjeta(page, 'Ticket promedio')).toContainText('—');
    await expect(page.getByRole('table', { name: 'Ventas por vendedor' })).toBeHidden();
  });

  test('con dos locales hay selector y cambia el local consultado', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockCierre(page, { locales: [PRINCIPAL, SUCURSAL] });
    await page.goto('/#/cierre-caja');
    await expect(tarjeta(page, 'Total vendido')).toContainText('9.675,00');
    expect(api.ultima().get('local_id')).toBe('5');

    await page.getByLabel('Local', { exact: true }).selectOption({ label: 'Sucursal' });
    await expect.poll(() => api.ultima().get('local_id')).toBe('6');
    await expect(tarjeta(page, 'Total vendido')).toContainText('9.675,00');
  });

  test('vendedor: por URL directa vuelve a Ventas y el menu no lo muestra', async ({ page }) => {
    await conSesion(page);
    await page.route(/\/api\//, r => r.fulfill(json(200, [])));
    await mockConfig(page, VENDEDOR);
    await page.goto('/#/cierre-caja');
    await expect(page).toHaveURL(/#\/ventas/);
    await expect(page.locator('.sidebar a', { hasText: 'Cierre de caja' })).toHaveCount(0);
  });

  test('sin medios de pago no hay tabla por medio y los totales siguen', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_SIN_MEDIOS);
    await mockCierre(page, {});
    await page.goto('/#/cierre-caja');

    await expect(tarjeta(page, 'Total vendido')).toContainText('9.675,00');
    await expect(page.getByRole('table', { name: 'Ventas por vendedor' })).toBeVisible();
    await expect(page.getByRole('table', { name: 'Ventas por medio de pago' })).toHaveCount(0);
  });

  test('error del servidor: se ve el mensaje y Reintentar lo recupera', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    await mockCierre(page, {
      respuesta: (_q, intento) => (intento === 1 ? { status: 500, body: { detail: 'Error interno' } } : null),
    });
    await page.goto('/#/cierre-caja');

    await expect(page.locator('.cierre p.error', { hasText: 'Error interno' })).toBeVisible();
    await expect(tarjeta(page, 'Total vendido')).toBeHidden();
    await page.getByRole('button', { name: 'Reintentar' }).click();
    await expect(tarjeta(page, 'Total vendido')).toContainText('9.675,00');
    await expect(page.locator('.cierre p.error', { hasText: 'Error interno' })).toBeHidden();
  });
});
