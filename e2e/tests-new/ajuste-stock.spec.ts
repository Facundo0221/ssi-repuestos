import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig } from './helpers';

type Fila = Record<string, unknown>;
type Ajuste = { id: number; body: any };

const ROOT_REPUESTOS = config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'root', nombreReal: 'Facundo' });
const ROOT_POLLERIA = config({
  slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan',
  off: ['inventario', 'historial_precios', 'importacion', 'compatibilidades'],
});

const PRINCIPAL = { id: 5, nombre: 'Principal', direccion: null, activo: true };
const SUCURSAL = { id: 6, nombre: 'Sucursal', direccion: null, activo: true };
const CATS = [{ id: 1, nombre: 'Motor' }];
const SUBS = [{ id: 11, nombre: 'Encendido', categoria_id: 1 }];

function prod(p: Fila & { id: number; nombre: string }): Fila {
  return {
    descripcion: null, precio: '1000.00', precio_costo: '800.00', precio_oferta: null, margen_individual: null,
    imagen_url: null, subcategoria_id: 11, moto_110: false, moto_150: false, moto_200: false,
    marca: null, medida: null, codigo_barras: null, stock: 0, stock_minimo: 0, unidad: 'unidad',
    activo: true, stock_local: null, ...p,
  };
}

const REPUESTOS = [
  prod({ id: 1, nombre: 'Bujía NGK', precio: '3500.00', stock: 4, stock_minimo: 10 }),
  prod({ id: 2, nombre: 'Cable de embrague', precio: '1800.00', stock: 0 }),
  prod({ id: 3, nombre: 'Aceite 10W40', precio: '9500.00', stock: 25, unidad: 'litro' }),
  prod({ id: 4, nombre: 'Pastilla vieja', precio: '2000.00', activo: false }),
];
const POLLERIA = [prod({ id: 1, nombre: 'Pollo entero', unidad: 'kg', precio: '4500.00' })];

// Backend simulado con estado: el ajuste actualiza el stock total del producto.
async function mockCatalogo(page: Page, o: {
  productos: Fila[]; locales?: any[]; error?: { status: number; body: unknown };
}) {
  const productos = o.productos.map(p => ({ ...p }));
  const ajustes: Ajuste[] = [];

  await page.route(/\/api\/categorias\//, r => {
    const ruta = new URL(r.request().url()).pathname.replace(/^\/api/, '');
    if (ruta === '/categorias/') return r.fulfill(json(200, CATS));
    const m = ruta.match(/^\/categorias\/(\d+)\/subcategorias$/);
    if (m) return r.fulfill(json(200, SUBS.filter(s => s.categoria_id === Number(m[1]))));
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });
  await page.route(/\/api\/locales\//, r => r.fulfill(json(200, o.locales ?? [PRINCIPAL, SUCURSAL])));
  await page.route(/\/api\/productos\//, r => {
    const req = r.request();
    const ruta = new URL(req.url()).pathname.replace(/^\/api/, '');
    if (req.method() === 'GET' && ruta === '/productos/') return r.fulfill(json(200, productos));
    const m = ruta.match(/^\/productos\/(\d+)\/ajuste-stock$/);
    if (req.method() === 'POST' && m) {
      const id = Number(m[1]);
      const body = JSON.parse(req.postData() ?? '{}');
      ajustes.push({ id, body });
      if (o.error) return r.fulfill(json(o.error.status, o.error.body));
      const p = productos.find(x => x.id === id)!;
      const antes = Number(p.stock);
      const despues = antes + Number(body.cantidad);
      p.stock = despues;
      return r.fulfill(json(200, {
        id: 900, producto_id: id, local_id: body.local_id ?? null, cantidad: body.cantidad,
        stock_antes: antes.toFixed(3), stock_despues: despues.toFixed(3),
        motivo: body.motivo ?? null, creado_en: '2026-12-27T10:00:00-03:00',
      }));
    }
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });
  return { ajustes };
}

async function abrir(page: Page, cfg: unknown, esperar: string) {
  await conSesion(page);
  await mockConfig(page, cfg);
  await page.goto('/#/productos');
  await expect(page.locator('tr.fila', { hasText: esperar })).toBeVisible();
}

const fila = (page: Page, nombre: string) => page.locator('tr.fila', { hasText: nombre });
const ajustar = (page: Page, nombre: string) =>
  fila(page, nombre).getByRole('button', { name: 'Ajustar stock' });
const modal = (page: Page) => page.getByRole('dialog', { name: 'Ajustar stock' });

test('entrada: registra el ajuste en el local elegido y actualiza el stock total', async ({ page }) => {
  const m = await mockCatalogo(page, { productos: REPUESTOS });
  await abrir(page, ROOT_REPUESTOS, 'Bujía NGK');

  await ajustar(page, 'Bujía NGK').click();
  const dlg = modal(page);
  await expect(dlg).toBeVisible();
  await expect(dlg.getByText('Stock total actual')).toBeVisible();

  await dlg.getByLabel('Local', { exact: true }).selectOption('6');
  await dlg.getByLabel('Cantidad', { exact: true }).fill('5');
  await dlg.getByLabel('Motivo (opcional)').fill('Compra a proveedor');
  await dlg.getByRole('button', { name: 'Registrar ajuste' }).click();

  await expect(dlg.getByText(/Stock total: 4(,000)? → 9(,000)?/)).toBeVisible();
  expect(m.ajustes).toEqual([{ id: 1, body: { cantidad: '5', local_id: 6, motivo: 'Compra a proveedor' } }]);

  await dlg.getByRole('button', { name: 'Listo' }).click();
  await expect(dlg).toHaveCount(0);
  await expect(fila(page, 'Bujía NGK').locator('td.num').nth(1)).toContainText('9');
});

test('salida: envía la cantidad negativa, acepta coma decimal y omite el motivo vacío', async ({ page }) => {
  const m = await mockCatalogo(page, { productos: REPUESTOS });
  await abrir(page, ROOT_REPUESTOS, 'Aceite 10W40');

  await ajustar(page, 'Aceite 10W40').click();
  const dlg = modal(page);
  await dlg.getByRole('group', { name: 'Tipo de ajuste' }).getByRole('button', { name: 'Salida' }).click();
  await dlg.getByLabel('Cantidad', { exact: true }).fill('1,5');
  await dlg.getByRole('button', { name: 'Registrar ajuste' }).click();

  await expect(dlg.getByText(/Stock total: 25/)).toBeVisible();
  expect(m.ajustes).toEqual([{ id: 3, body: { cantidad: '-1.5', local_id: 5 } }]);
  await dlg.getByRole('button', { name: 'Listo' }).click();
  await expect(fila(page, 'Aceite 10W40').locator('td.num').nth(1)).toContainText('23');
});

test('un rechazo del servidor se muestra en el modal sin perder lo escrito', async ({ page }) => {
  await mockCatalogo(page, {
    productos: REPUESTOS,
    error: { status: 400, body: { detail: 'Stock resultante en ese local (-2.000) no puede ser negativo' } },
  });
  await abrir(page, ROOT_REPUESTOS, 'Cable de embrague');

  await ajustar(page, 'Cable de embrague').click();
  const dlg = modal(page);
  await dlg.getByRole('group', { name: 'Tipo de ajuste' }).getByRole('button', { name: 'Salida' }).click();
  await dlg.getByLabel('Cantidad', { exact: true }).fill('2');
  await dlg.getByRole('button', { name: 'Registrar ajuste' }).click();

  await expect(dlg.getByText('no puede ser negativo')).toBeVisible();
  await expect(dlg.getByLabel('Cantidad', { exact: true })).toHaveValue('2');
  await expect(dlg.getByRole('button', { name: 'Registrar ajuste' })).toBeEnabled();
});

test('cantidad inválida: avisa y no deja registrar (entero para unidad)', async ({ page }) => {
  const m = await mockCatalogo(page, { productos: REPUESTOS });
  await abrir(page, ROOT_REPUESTOS, 'Bujía NGK');

  await ajustar(page, 'Bujía NGK').click();
  const dlg = modal(page);
  await dlg.getByLabel('Cantidad', { exact: true }).fill('1,5');
  await expect(dlg.getByText('Ingresá un número entero mayor a 0.')).toBeVisible();
  await expect(dlg.getByRole('button', { name: 'Registrar ajuste' })).toBeDisabled();

  await dlg.getByLabel('Cantidad', { exact: true }).fill('0');
  await expect(dlg.getByRole('button', { name: 'Registrar ajuste' })).toBeDisabled();
  expect(m.ajustes).toEqual([]);
});

test('sin botón en productos inactivos ni en negocios sin inventario', async ({ page }) => {
  await mockCatalogo(page, { productos: REPUESTOS });
  await abrir(page, ROOT_REPUESTOS, 'Bujía NGK');
  await expect(ajustar(page, 'Bujía NGK')).toHaveCount(1);

  await page.getByLabel('Mostrar inactivos').check();
  await expect(fila(page, 'Pastilla vieja')).toBeVisible();
  await expect(ajustar(page, 'Pastilla vieja')).toHaveCount(0);
});

test('pollería (sin inventario): no existe el botón Ajustar stock', async ({ page }) => {
  await mockCatalogo(page, { productos: POLLERIA });
  await abrir(page, ROOT_POLLERIA, 'Pollo entero');
  await expect(page.getByRole('button', { name: 'Ajustar stock' })).toHaveCount(0);
});
