import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig } from './helpers';

type Fila = Record<string, any>;
type Llamada = { local: number; body: any };

const OFF_POLLERIA = ['inventario', 'historial_precios', 'importacion', 'compatibilidades'];
const ROOT_POLLERIA = config({ slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan', off: OFF_POLLERIA });

const PRINCIPAL = { id: 5, nombre: 'Principal', direccion: null, activo: true };
const SUCURSAL = { id: 6, nombre: 'Sucursal', direccion: null, activo: true };
const CATS = [{ id: 1, nombre: 'Pollo' }];
const SUBS = [
  { id: 11, nombre: 'Entero', categoria_id: 1 },
  { id: 12, nombre: 'Procesado', categoria_id: 1 },
];

function prod(p: Fila): Fila {
  return {
    descripcion: null, precio: '1000.00', precio_costo: '800.00', precio_oferta: null, margen_individual: null,
    imagen_url: null, subcategoria_id: null, moto_110: false, moto_150: false, moto_200: false,
    marca: null, medida: null, codigo_barras: null, stock: 0, stock_minimo: 0, unidad: 'unidad',
    activo: true, stock_local: null, ...p,
  };
}

const CATALOGO = [
  prod({ id: 1, nombre: 'Pollo entero', unidad: 'kg', precio: '4500.00', subcategoria_id: 11 }),
  prod({ id: 2, nombre: 'Alitas', unidad: 'unidad', precio: '1800.00', subcategoria_id: 11 }),
  prod({ id: 3, nombre: 'Milanesa', unidad: 'kg', precio: '5000.00', precio_oferta: '4000.00', subcategoria_id: 12 }),
];

// VentaOut como lo calcula el servidor: subtotal por linea redondeado mitad-arriba, total = suma.
function ventaOut(productos: Fila[], body: any, local: number) {
  let total = 0;
  const items = body.items.map((it: any, i: number) => {
    const p = productos.find(x => x.id === it.producto_id)!;
    const precio = Number(p.precio_oferta) > 0 ? String(p.precio_oferta) : String(p.precio);
    const [e, d = ''] = String(it.cantidad).split('.');
    const milesimas = Number(e) * 1000 + Number((d + '000').slice(0, 3));
    const [pe, pd = ''] = precio.split('.');
    const centavos = Number(pe) * 100 + Number((pd + '00').slice(0, 2));
    const sub = Math.floor((milesimas * centavos + 500) / 1000);
    total += sub;
    return {
      id: i + 1, producto_id: it.producto_id, cantidad: it.cantidad,
      precio_unitario: precio, subtotal: (sub / 100).toFixed(2),
    };
  });
  return {
    id: 77, local_id: local, usuario_id: 1, total: (total / 100).toFixed(2), notas: null,
    medio_pago: body.medio_pago ?? null, anulada: false, anulada_motivo: null, anulada_en: null,
    creado_en: '2026-12-24T15:20:00-03:00', items,
  };
}

type Respuesta = 'abortar' | { status: number; body: unknown } | null;

async function mockPos(page: Page, o: {
  productos?: Fila[]; locales?: any[];
  venta?: (intento: number, body: any, local: number) => Respuesta;
}) {
  const productos = o.productos ?? CATALOGO;
  const llamadas: Llamada[] = [];
  let intento = 0;

  await page.route(/\/api\/locales\//, r => r.fulfill(json(200, o.locales ?? [PRINCIPAL])));
  await page.route(/\/api\/categorias\//, r => {
    const ruta = new URL(r.request().url()).pathname.replace(/^\/api/, '');
    if (ruta === '/categorias/') return r.fulfill(json(200, CATS));
    const m = ruta.match(/^\/categorias\/(\d+)\/subcategorias$/);
    if (m) return r.fulfill(json(200, SUBS.filter(s => s.categoria_id === Number(m[1]))));
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });
  await page.route(/\/api\/productos\//, r => r.fulfill(json(200, productos)));
  await page.route(/\/api\/ventas\/local\/\d+$/, r => {
    const local = Number(new URL(r.request().url()).pathname.match(/(\d+)$/)![1]);
    const body = JSON.parse(r.request().postData() ?? '{}');
    llamadas.push({ local, body });
    intento += 1;
    const custom = o.venta ? o.venta(intento, body, local) : null;
    if (custom === 'abortar') return r.abort('failed');
    if (custom) return r.fulfill(json(custom.status, custom.body));
    return r.fulfill(json(201, ventaOut(productos, body, local)));
  });
  return { llamadas };
}

const tarjeta = (page: Page, nombre: string) => page.locator('.pos-card', { hasText: nombre });
const linea = (page: Page, nombre: string) => page.locator('.pos-linea', { hasText: nombre });
const cobrar = (page: Page) => page.getByRole('button', { name: /^Cobrar/ });

test.describe('B4.1: POS', () => {
  test('polleria: venta por kg y por unidad cobrada con QR', async ({ page }) => {
    const problemas: string[] = [];
    page.on('console', m => {
      const t = m.text();
      if ((m.type() === 'error' || m.type() === 'warning') &&
          (t.includes('Content Security Policy') || t.includes('Alpine Expression'))) problemas.push(t);
    });
    page.on('pageerror', e => problemas.push(String(e)));

    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    const api = await mockPos(page, {});
    await page.goto('/#/ventas');

    await expect(page.locator('.pos-card')).toHaveCount(3);
    await expect(tarjeta(page, 'Pollo entero')).toContainText('/kg');
    await expect(tarjeta(page, 'Alitas')).toContainText('c/u');
    await expect(tarjeta(page, 'Milanesa')).toContainText('4.000,00');
    await expect(tarjeta(page, 'Milanesa')).toContainText('5.000,00');
    await expect(tarjeta(page, 'Milanesa')).toContainText('Oferta');
    await expect(page.locator('.pos')).not.toContainText(/stock/i);

    // Por kg: el ticket se abre con la cantidad enfocada para tipear el peso.
    await tarjeta(page, 'Pollo entero').click();
    const kg = page.getByLabel('Cantidad de Pollo entero');
    await expect(kg).toBeFocused();
    await kg.fill('1,350');
    await expect(linea(page, 'Pollo entero')).toContainText('6.075,00');

    // Por unidad: cada toque suma 1.
    await tarjeta(page, 'Alitas').click();
    await tarjeta(page, 'Alitas').click();
    await expect(page.getByLabel('Cantidad de Alitas')).toHaveValue('2');
    await expect(linea(page, 'Alitas')).toContainText('3.600,00');
    await expect(page.locator('.pos-total')).toContainText('9.675,00');

    await expect(page.getByRole('button', { name: 'Efectivo' })).toHaveAttribute('aria-pressed', 'true');
    await page.getByRole('button', { name: 'QR' }).click();
    await expect(page.getByRole('button', { name: 'QR' })).toHaveAttribute('aria-pressed', 'true');
    await expect(cobrar(page)).toContainText('9.675,00');
    await cobrar(page).click();

    const ticket = page.locator('.pos-ticket');
    await expect(ticket).toContainText('Venta registrada');
    await expect(ticket).toContainText('Venta #77');
    await expect(ticket).toContainText('15:20');
    await expect(ticket).toContainText('Pollo entero');
    await expect(ticket).toContainText('1,350 kg');
    await expect(ticket).toContainText('9.675,00');
    await expect(ticket).toContainText('QR');
    expect(api.llamadas).toEqual([{
      local: 5,
      body: {
        items: [{ producto_id: 1, cantidad: '1.350' }, { producto_id: 2, cantidad: '2.000' }],
        medio_pago: 'qr',
      },
    }]);

    await page.getByRole('button', { name: 'Nueva venta' }).click();
    await expect(ticket).toContainText('Tocá un producto para agregarlo.');
    await expect(ticket).not.toContainText('Venta registrada');
    expect(problemas, problemas.join(' | ')).toEqual([]);
  });

  test('el total en pantalla es la suma de subtotales redondeados', async ({ page }) => {
    const tres = ['A', 'B', 'C'].map((n, i) =>
      prod({ id: i + 1, nombre: `Corte ${n}`, unidad: 'kg', precio: '1.15', subcategoria_id: 11 }));
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    await mockPos(page, { productos: tres });
    await page.goto('/#/ventas');

    for (const n of ['A', 'B', 'C']) {
      await tarjeta(page, `Corte ${n}`).click();
      await page.getByLabel(`Cantidad de Corte ${n}`).fill('0,333');
      await expect(linea(page, `Corte ${n}`)).toContainText('0,38');
    }
    // 3 x 0,38 = 1,14 (sin redondear por linea daria 1,15 y el ticket no cerraria)
    await expect(page.locator('.pos-total')).toContainText('1,14');
  });

  test('sin medios_pago: no hay selector y el body no lleva medio_pago', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, config({
      slug: 'generica', nombre: 'Genérica', rol: 'root', off: [...OFF_POLLERIA, 'medios_pago'],
    }));
    const api = await mockPos(page, {});
    await page.goto('/#/ventas');

    await tarjeta(page, 'Alitas').click();
    await expect(page.getByRole('group', { name: 'Medio de pago' })).toHaveCount(0);
    await cobrar(page).click();
    await expect(page.locator('.pos-ticket')).toContainText('Venta registrada');
    expect(api.llamadas).toEqual([{ local: 5, body: { items: [{ producto_id: 2, cantidad: '1.000' }] } }]);
  });

  test('cantidades invalidas bloquean el cobro', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    await mockPos(page, {});
    await page.goto('/#/ventas');

    await tarjeta(page, 'Pollo entero').click();
    const kg = page.getByLabel('Cantidad de Pollo entero');
    await kg.fill('1,2345');
    await expect(linea(page, 'Pollo entero')).toContainText('hasta 3 decimales');
    await expect(cobrar(page)).toBeDisabled();
    await kg.fill('abc');
    await expect(cobrar(page)).toBeDisabled();
    await kg.fill('1,5');
    await expect(cobrar(page)).toBeEnabled();

    await tarjeta(page, 'Alitas').click();
    await page.getByLabel('Cantidad de Alitas').fill('1,5');
    await expect(linea(page, 'Alitas')).toContainText('número entero');
    await expect(cobrar(page)).toBeDisabled();
    await page.getByLabel('Cantidad de Alitas').fill('2');
    await expect(cobrar(page)).toBeEnabled();
  });

  test('un 400 muestra el detalle, conserva el carrito y deja reintentar', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    const api = await mockPos(page, {
      venta: n => n === 1
        ? { status: 400, body: { detail: "Stock insuficiente en este local para 'Alitas' (disponible: 1, pedido: 2)" } }
        : null,
    });
    await page.goto('/#/ventas');

    await tarjeta(page, 'Alitas').click();
    await cobrar(page).click();
    const ticket = page.locator('.pos-ticket');
    await expect(ticket).toContainText('Stock insuficiente en este local');
    await expect(page.locator('.pos-linea')).toHaveCount(1);
    await expect(ticket).not.toContainText('Venta registrada');
    await expect(cobrar(page)).toBeEnabled();

    await cobrar(page).click();
    await expect(ticket).toContainText('Venta registrada');
    expect(api.llamadas).toHaveLength(2);
  });

  test('error de red: avisa que puede haberse registrado y no reintenta solo', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    const api = await mockPos(page, { venta: () => 'abortar' });
    await page.goto('/#/ventas');

    await tarjeta(page, 'Alitas').click();
    await cobrar(page).click();
    const ticket = page.locator('.pos-ticket');
    await expect(ticket).toContainText('Verificá antes de volver a cobrar');
    await expect(page.locator('.pos-linea')).toHaveCount(1);
    await expect(ticket).not.toContainText('Venta registrada');
    expect(api.llamadas).toHaveLength(1);
  });

  test('vendedor: local fijo sin selector', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, config({
      slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'vendedor', nombreReal: 'Ana', off: OFF_POLLERIA, localId: 5,
    }));
    const api = await mockPos(page, { locales: [PRINCIPAL, SUCURSAL] });
    await page.goto('/#/ventas');

    await expect(page.locator('.pos-card')).toHaveCount(3);
    await expect(page.getByLabel('Local', { exact: true })).toHaveCount(0);
    await expect(page.locator('.pos-local')).toHaveText('Principal');
    await tarjeta(page, 'Alitas').click();
    await cobrar(page).click();
    await expect(page.locator('.pos-ticket')).toContainText('Ana');
    expect(api.llamadas.map(l => l.local)).toEqual([5]);
  });

  test('vendedor sin local asignado: se bloquea el POS', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, config({
      slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'vendedor', off: OFF_POLLERIA, localId: null,
    }));
    await mockPos(page, {});
    await page.goto('/#/ventas');

    await expect(page.locator('.pos')).toContainText('Sin local asignado');
    await expect(page.locator('.pos-card')).toHaveCount(0);
  });

  test('gerente con dos locales elige a cual vende', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, config({
      slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'gerente', nombreReal: 'Gus', off: OFF_POLLERIA,
    }));
    const api = await mockPos(page, { locales: [PRINCIPAL, SUCURSAL] });
    await page.goto('/#/ventas');

    const selector = page.getByLabel('Local', { exact: true });
    await expect(selector).toBeVisible();
    await selector.selectOption({ label: 'Sucursal' });
    await tarjeta(page, 'Alitas').click();
    await cobrar(page).click();
    await expect(page.locator('.pos-ticket')).toContainText('Venta registrada');
    expect(api.llamadas.map(l => l.local)).toEqual([6]);
  });

  test('un 401 al cobrar vuelve al login', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    await mockPos(page, { venta: () => ({ status: 401, body: { detail: 'No autenticado' } }) });
    await page.goto('/#/ventas');

    await tarjeta(page, 'Alitas').click();
    await cobrar(page).click();
    await expect(page.locator('.login-form')).toBeVisible();
  });

  test('quitar una linea y vaciar el ticket', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    await mockPos(page, {});
    await page.goto('/#/ventas');

    await tarjeta(page, 'Alitas').click();
    await tarjeta(page, 'Pollo entero').click();
    await page.getByLabel('Cantidad de Pollo entero').fill('1');
    await expect(page.locator('.pos-linea')).toHaveCount(2);
    await page.getByRole('button', { name: 'Quitar Alitas' }).click();
    await expect(page.locator('.pos-linea')).toHaveCount(1);
    await page.getByRole('button', { name: 'Vaciar' }).click();
    await expect(page.locator('.pos-ticket')).toContainText('Tocá un producto para agregarlo.');
    await expect(cobrar(page)).toBeDisabled();
  });

  test('celular: barra inferior y ticket como panel', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 800 });
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    await mockPos(page, {});
    await page.goto('/#/ventas');

    const ticket = page.locator('.pos-ticket');
    await expect(ticket).toBeHidden();
    await tarjeta(page, 'Alitas').click();
    await expect(page.locator('.pos-barra')).toContainText('1 ítem');
    await expect(page.locator('.pos-barra')).toContainText('1.800,00');
    await expect(ticket).toBeHidden();

    await page.getByRole('button', { name: 'Ver ticket' }).click();
    await expect(ticket).toBeVisible();
    await cobrar(page).click();
    await expect(ticket).toContainText('Venta registrada');
    await page.getByRole('button', { name: 'Cerrar ticket' }).click();
    await expect(ticket).toBeHidden();
  });
});
