import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig } from './helpers';

type Fila = Record<string, any>;
type StockPorLocal = Record<number, Record<number, string>>;

// Repuestos: todos los modulos ON (inventario y compatibilidades incluidos).
const REPUESTOS = config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'root', nombreReal: 'Facundo' });
const POLLERIA = config({
  slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan',
  off: ['inventario', 'historial_precios', 'importacion', 'compatibilidades'],
});

const PRINCIPAL = { id: 5, nombre: 'Principal', direccion: null, activo: true };
const SUCURSAL = { id: 6, nombre: 'Sucursal', direccion: null, activo: true };
const DEPOSITO = { id: 7, nombre: 'Depósito', direccion: null, activo: true };
const CATS = [{ id: 1, nombre: 'Repuestos' }];
const SUBS = [{ id: 11, nombre: 'Motor', categoria_id: 1 }];

function prod(p: Fila): Fila {
  return {
    descripcion: null, precio: '1000.00', precio_costo: '800.00', precio_oferta: null, margen_individual: null,
    imagen_url: null, subcategoria_id: 11, moto_110: false, moto_150: false, moto_200: false,
    marca: null, medida: null, codigo_barras: null, stock: 0, stock_minimo: 0, unidad: 'unidad',
    activo: true, stock_local: null, ...p,
  };
}

const CATALOGO = [
  prod({ id: 1, nombre: 'Filtro de aceite', precio: '2500.00', moto_110: true, moto_150: true }),
  prod({ id: 2, nombre: 'Cadena 428', precio: '18000.00', moto_110: true }),
  prod({ id: 3, nombre: 'Bujía NGK', precio: '3200.00', moto_150: true, moto_200: true }),
  prod({ id: 4, nombre: 'Pastillas de freno', precio: '9500.00', moto_200: true }),
];

// stock_local viaja como string ("12.000"): el backend lo serializa como Decimal.
const stockInicial = (): StockPorLocal => ({
  5: { 1: '12.000', 2: '3.000', 3: '0.000', 4: '7.000' },
  6: { 1: '0.000', 2: '20.000', 3: '5.000', 4: '0.000' },
});

async function mockPos(page: Page, o: {
  locales?: any[]; stock?: StockPorLocal; venta?: (body: any) => { status: number; body: unknown };
}) {
  const estado = { pedidos: [] as (number | null)[], ventas: [] as any[], stock: o.stock ?? ({} as StockPorLocal) };

  await page.route(/\/api\/locales\//, r => r.fulfill(json(200, o.locales ?? [PRINCIPAL])));
  await page.route(/\/api\/categorias\//, r => {
    const ruta = new URL(r.request().url()).pathname.replace(/^\/api/, '');
    if (ruta === '/categorias/') return r.fulfill(json(200, CATS));
    const m = ruta.match(/^\/categorias\/(\d+)\/subcategorias$/);
    if (m) return r.fulfill(json(200, SUBS.filter(s => s.categoria_id === Number(m[1]))));
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });
  await page.route(/\/api\/productos\//, r => {
    const raw = new URL(r.request().url()).searchParams.get('local_id');
    const local = raw === null ? null : Number(raw);
    estado.pedidos.push(local);
    const filas = CATALOGO.map(p => ({
      ...p, stock_local: local === null ? null : (estado.stock[local]?.[p.id] ?? '0.000'),
    }));
    return r.fulfill(json(200, filas));
  });
  await page.route(/\/api\/ventas\/local\/\d+$/, r => {
    const body = JSON.parse(r.request().postData() ?? '{}');
    estado.ventas.push(body);
    const res = o.venta ? o.venta(body) : { status: 500, body: { detail: 'sin mock' } };
    return r.fulfill(json(res.status, res.body));
  });
  return estado;
}

async function abrir(page: Page, cfg: unknown) {
  await conSesion(page);
  await mockConfig(page, cfg);
  await page.goto('/#/ventas');
  await expect(page.getByLabel('Buscar productos')).toBeVisible();
}

const tarjeta = (page: Page, nombre: string) => page.locator('.pos-card', { hasText: nombre });
const cobrar = (page: Page) => page.getByRole('button', { name: /^Cobrar/ });

test('con inventario pide el catálogo del local, muestra el stock y bloquea lo que no tiene', async ({ page }) => {
  const m = await mockPos(page, { stock: stockInicial() });
  await abrir(page, REPUESTOS);

  expect(m.pedidos).toEqual([5]);
  await expect(tarjeta(page, 'Filtro de aceite').locator('.pos-card-stock')).toHaveText('Stock: 12');
  await expect(tarjeta(page, 'Cadena 428').locator('.pos-card-stock')).toHaveText('Stock: 3');
  await expect(tarjeta(page, 'Bujía NGK')).toBeDisabled();
  await expect(tarjeta(page, 'Filtro de aceite')).toBeEnabled();
  await expect(page.getByText('Sin productos con stock en este local.')).toHaveCount(0);
});

test('cambiar de local vuelve a pedir el catálogo con el local nuevo', async ({ page }) => {
  const m = await mockPos(page, { locales: [PRINCIPAL, SUCURSAL, DEPOSITO], stock: stockInicial() });
  await abrir(page, REPUESTOS);
  expect(m.pedidos).toEqual([5]);

  await page.getByLabel('Local', { exact: true }).selectOption('6');
  await expect.poll(() => m.pedidos).toEqual([5, 6]);
  await expect(tarjeta(page, 'Bujía NGK')).toBeEnabled();
  await expect(tarjeta(page, 'Bujía NGK').locator('.pos-card-stock')).toHaveText('Stock: 5');
  await expect(tarjeta(page, 'Filtro de aceite')).toBeDisabled();

  // Un local sin stock cargado: todo en cero.
  await page.getByLabel('Local', { exact: true }).selectOption('7');
  await expect.poll(() => m.pedidos).toEqual([5, 6, 7]);
  await expect(page.getByText('Sin productos con stock en este local.')).toBeVisible();
});

test('una cantidad mayor al stock marca la línea y bloquea Cobrar, sin recortar lo escrito', async ({ page }) => {
  await mockPos(page, { stock: stockInicial() });
  await abrir(page, REPUESTOS);

  await tarjeta(page, 'Cadena 428').click();
  const cantidad = page.getByLabel('Cantidad de Cadena 428');
  await cantidad.fill('5');

  await expect(page.getByText('Solo 3 disponibles.')).toBeVisible();
  await expect(cantidad).toHaveValue('5');
  await expect(cobrar(page)).toBeDisabled();

  await cantidad.fill('3');
  await expect(page.getByText('Solo 3 disponibles.')).toHaveCount(0);
  await expect(cobrar(page)).toBeEnabled();
});

test('si el servidor rechaza por stock: muestra el mensaje, conserva el carrito y refresca el catálogo', async ({ page }) => {
  const stock = stockInicial();
  const m = await mockPos(page, {
    stock,
    venta: () => {
      stock[5][2] = '1.000'; // otra caja vendio mientras tanto
      return {
        status: 400,
        body: { detail: "Stock insuficiente en este local para 'Cadena 428' (disponible: 1, pedido: 3)" },
      };
    },
  });
  await abrir(page, REPUESTOS);

  await tarjeta(page, 'Cadena 428').click();
  await page.getByLabel('Cantidad de Cadena 428').fill('3');
  await cobrar(page).click();

  await expect(page.getByText("Stock insuficiente en este local para 'Cadena 428'")).toBeVisible();
  await expect(page.getByLabel('Cantidad de Cadena 428')).toHaveValue('3');
  await expect.poll(() => m.pedidos.length).toBe(2);
  await expect(tarjeta(page, 'Cadena 428').locator('.pos-card-stock')).toHaveText('Stock: 1');
  await expect(page.getByText('Solo 1 disponible.')).toBeVisible();
  await expect(cobrar(page)).toBeDisabled();
});

test('filtro de cilindrada: se combina con la búsqueda', async ({ page }) => {
  await mockPos(page, { stock: stockInicial() });
  await abrir(page, REPUESTOS);

  const cil = page.getByRole('group', { name: 'Cilindrada' });
  await cil.getByRole('button', { name: '150 cc' }).click();
  await expect(tarjeta(page, 'Filtro de aceite')).toHaveCount(1);
  await expect(tarjeta(page, 'Bujía NGK')).toHaveCount(1);
  await expect(tarjeta(page, 'Cadena 428')).toHaveCount(0);
  await expect(tarjeta(page, 'Pastillas de freno')).toHaveCount(0);

  await page.getByLabel('Buscar productos').fill('buj');
  await expect(tarjeta(page, 'Bujía NGK')).toHaveCount(1);
  await expect(tarjeta(page, 'Filtro de aceite')).toHaveCount(0);

  await cil.getByRole('button', { name: '110 cc' }).click();
  await expect(tarjeta(page, 'Bujía NGK')).toHaveCount(0);
  await expect(page.getByText('Sin productos para mostrar.')).toBeVisible();

  await cil.getByRole('button', { name: 'Todas' }).click();
  await expect(tarjeta(page, 'Bujía NGK')).toHaveCount(1);
});

test('sin inventario ni compatibilidades (pollería): no pide local_id, no muestra stock ni cilindrada', async ({ page }) => {
  const m = await mockPos(page, {});
  await abrir(page, POLLERIA);

  expect(m.pedidos).toEqual([null]);
  await expect(page.locator('.pos-card-stock')).toHaveCount(0);
  await expect(page.getByRole('group', { name: 'Cilindrada' })).toHaveCount(0);
  await expect(tarjeta(page, 'Cadena 428')).toBeEnabled();
});
