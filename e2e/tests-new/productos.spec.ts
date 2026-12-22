import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig } from './helpers';

type Fila = Record<string, unknown>;
type Llamada = { metodo: string; ruta: string; body: unknown };
type Cat = { id: number; nombre: string };
type Sub = { id: number; nombre: string; categoria_id: number };

const ROOT_REPUESTOS = config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'root', nombreReal: 'Facundo' });
const ROOT_POLLERIA = config({
  slug: 'pollo-juan', nombre: 'Pollería Juan', rol: 'root', nombreReal: 'Juan',
  off: ['inventario', 'historial_precios', 'importacion', 'compatibilidades'],
});

const CATS: Cat[] = [{ id: 1, nombre: 'Motor' }, { id: 2, nombre: 'Frenos' }];
const SUBS: Sub[] = [
  { id: 11, nombre: 'Encendido', categoria_id: 1 },
  { id: 12, nombre: 'Embrague', categoria_id: 1 },
  { id: 21, nombre: 'Pastillas', categoria_id: 2 },
];
const CATS_POLLERIA: Cat[] = [{ id: 1, nombre: 'Pollo' }];
const SUBS_POLLERIA: Sub[] = [{ id: 11, nombre: 'Entero', categoria_id: 1 }];

function prod(p: Fila & { id: number; nombre: string }): Fila {
  return {
    descripcion: null, precio: '1000.00', precio_costo: '800.00', precio_oferta: null, margen_individual: null,
    imagen_url: null, subcategoria_id: null, moto_110: false, moto_150: false, moto_200: false,
    marca: null, medida: null, codigo_barras: null, stock: 0, stock_minimo: 0, unidad: 'unidad',
    activo: true, stock_local: null, ...p,
  };
}

const LEGACY = [
  prod({ id: 1, nombre: 'Bujía NGK', marca: 'NGK', precio: '3500.00', precio_oferta: '3000.00', stock: 4,
    stock_minimo: 10, subcategoria_id: 11, codigo_barras: '779001', moto_110: true }),
  prod({ id: 2, nombre: 'Cable de embrague', precio: '1800.00', stock: 0, stock_minimo: 3, subcategoria_id: 12 }),
  prod({ id: 3, nombre: 'Aceite 10W40', precio: '9500.00', stock: 25, unidad: 'litro', subcategoria_id: 11 }),
  prod({ id: 4, nombre: 'Pastilla vieja', precio: '2000.00', activo: false, subcategoria_id: 21 }),
];

// Backend simulado y con estado. Devuelve las llamadas que no son GET para verificarlas.
async function mockCatalogo(page: Page, o: { productos: Fila[]; cats?: Cat[]; subs?: Sub[] }) {
  const productos = o.productos.map(p => ({ ...p }));
  const cats = o.cats ?? CATS;
  const subs = o.subs ?? SUBS;
  const llamadas: Llamada[] = [];
  let siguiente = 500;

  await page.route(/\/api\/categorias\//, r => {
    const ruta = new URL(r.request().url()).pathname.replace(/^\/api/, '');
    if (ruta === '/categorias/') return r.fulfill(json(200, cats));
    const m = ruta.match(/^\/categorias\/(\d+)\/subcategorias$/);
    if (m) return r.fulfill(json(200, subs.filter(s => s.categoria_id === Number(m[1]))));
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });

  await page.route(/\/api\/productos\//, r => {
    const req = r.request();
    const ruta = new URL(req.url()).pathname.replace(/^\/api/, '');
    const metodo = req.method();
    const crudo = req.postData();
    const body = crudo ? JSON.parse(crudo) : null;
    if (metodo !== 'GET') llamadas.push({ metodo, ruta, body });

    if (metodo === 'GET' && ruta === '/productos/') return r.fulfill(json(200, productos));
    if (metodo === 'POST' && ruta === '/productos/') {
      const nuevo = prod({ ...(body as Fila), id: siguiente++, nombre: String((body as Fila).nombre) });
      productos.push(nuevo);
      return r.fulfill(json(201, nuevo));
    }
    const m = ruta.match(/^\/productos\/(\d+)$/);
    if (metodo === 'PATCH' && m) {
      const p = productos.find(x => x.id === Number(m[1]));
      if (p) Object.assign(p, body);
      return r.fulfill(json(200, p));
    }
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });
  return { llamadas };
}

const campo = (page: Page, nombre: string) => page.locator('.modal').getByLabel(nombre, { exact: true });

test.describe('B3.2: Productos', () => {
  test('repuestos: lista ordenada con subcategoria, oferta, stock y acciones', async ({ page }) => {
    const problemas: string[] = [];
    page.on('console', m => {
      if (m.type() === 'error' && m.text().includes('Content Security Policy')) problemas.push(m.text());
    });
    page.on('pageerror', e => problemas.push(String(e)));

    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    await mockCatalogo(page, { productos: LEGACY });
    await page.goto('/#/productos');

    const filas = page.locator('.fila');
    await expect(filas).toHaveCount(3);
    await expect(filas.nth(0)).toContainText('Aceite 10W40');
    await expect(filas.nth(1)).toContainText('Bujía NGK');
    await expect(filas.nth(1)).toContainText('Motor › Encendido');
    await expect(filas.nth(1)).toContainText('3.500,00');
    await expect(filas.nth(1)).toContainText('3.000,00');
    await expect(page.locator('thead')).toContainText('Stock');
    await expect(filas.nth(1).locator('.stock-pill')).toHaveText('4');
    await expect(filas.nth(1).getByRole('button', { name: 'Desactivar' })).toBeVisible();
    await expect(filas.nth(1).getByRole('button', { name: 'Reactivar' })).toBeHidden();
    await expect(page.locator('.sidebar a', { hasText: 'Productos' })).toHaveClass(/active/);
    expect(problemas, problemas.join(' | ')).toEqual([]);
  });

  test('polleria: sin columna de stock, sin stock minimo ni compatibilidades', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    await mockCatalogo(page, {
      productos: [prod({ id: 1, nombre: 'Pollo entero', unidad: 'kg', precio: '4500.00', subcategoria_id: 11 })],
      cats: CATS_POLLERIA, subs: SUBS_POLLERIA,
    });
    await page.goto('/#/productos');

    await expect(page.locator('.fila')).toHaveCount(1);
    await expect(page.locator('.fila')).toContainText('Pollo › Entero');
    await expect(page.locator('thead')).not.toContainText('Stock');
    await expect(page.getByLabel('Stock bajo')).toHaveCount(0);
    await expect(page.getByLabel('Con stock')).toHaveCount(0);

    await page.getByRole('button', { name: '+ Nuevo producto' }).click();
    await expect(campo(page, 'Unidad')).toBeVisible();
    await expect(campo(page, 'Stock mínimo')).toHaveCount(0);
    await expect(page.locator('.modal').getByText('110 cc')).toHaveCount(0);
  });

  test('crear un producto por kg (polleria)', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    const api = await mockCatalogo(page, { productos: [], cats: CATS_POLLERIA, subs: SUBS_POLLERIA });
    await page.goto('/#/productos');

    await expect(page.locator('tr', { hasText: 'Sin productos.' })).toBeVisible();
    await page.getByRole('button', { name: '+ Nuevo producto' }).click();
    const guardar = page.locator('.modal').getByRole('button', { name: 'Guardar' });
    await expect(guardar).toBeDisabled();
    await campo(page, 'Nombre').fill('Pechuga');
    await campo(page, 'Precio').fill('5200,5');
    await campo(page, 'Unidad').selectOption('kg');
    await campo(page, 'Subcategoría').selectOption({ label: 'Pollo › Entero' });
    await expect(guardar).toBeEnabled();
    await guardar.click();

    await expect(page.locator('.modal')).toHaveCount(0);
    await expect(page.locator('.fila', { hasText: 'Pechuga' })).toBeVisible();
    expect(api.llamadas).toEqual([{
      metodo: 'POST', ruta: '/productos/',
      body: {
        nombre: 'Pechuga', descripcion: null, precio: '5200.50', unidad: 'kg', subcategoria_id: 11,
        marca: null, medida: null, codigo_barras: null, precio_costo: null, precio_oferta: null, imagen_url: null,
      },
    }]);
  });

  test('editar: el PATCH envia solo los campos que cambiaron; sin cambios no llama', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    const api = await mockCatalogo(page, { productos: LEGACY });
    await page.goto('/#/productos');

    await page.locator('.fila', { hasText: 'Bujía NGK' }).getByRole('button', { name: 'Editar' }).click();
    await expect(campo(page, 'Nombre')).toHaveValue('Bujía NGK');
    await expect(campo(page, 'Precio')).toHaveValue('3500.00');
    await expect(campo(page, 'Subcategoría')).toHaveValue('11');
    await campo(page, 'Precio').fill('3800');
    await campo(page, 'Unidad').selectOption('litro');
    await page.locator('.modal').getByRole('button', { name: 'Guardar' }).click();
    await expect(page.locator('.modal')).toHaveCount(0);
    await expect(page.locator('.fila', { hasText: 'Bujía NGK' })).toContainText('3.800,00');

    await page.locator('.fila', { hasText: 'Aceite 10W40' }).getByRole('button', { name: 'Editar' }).click();
    await page.locator('.modal').getByRole('button', { name: 'Guardar' }).click();
    await expect(page.locator('.modal')).toHaveCount(0);

    expect(api.llamadas).toEqual([
      { metodo: 'PATCH', ruta: '/productos/1', body: { precio: '3800.00', unidad: 'litro' } },
    ]);
  });

  test('filtros: texto, subcategoria, ofertas y stock bajo', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    await mockCatalogo(page, { productos: LEGACY });
    await page.goto('/#/productos');

    const filas = page.locator('.fila');
    await page.getByLabel('Buscar productos').fill('cable');
    await expect(filas).toHaveCount(1);
    await expect(filas.first()).toContainText('Cable de embrague');
    await page.getByLabel('Buscar productos').fill('');

    const sub = page.getByLabel('Filtrar por subcategoría');
    await sub.selectOption({ label: 'Motor › Encendido' });
    await expect(filas).toHaveCount(2);
    await page.getByLabel('Solo ofertas').check();
    await expect(filas).toHaveCount(1);
    await expect(filas.first()).toContainText('Bujía NGK');
    await page.getByLabel('Solo ofertas').uncheck();
    await sub.selectOption('');

    await page.getByLabel('Stock bajo').check();
    await expect(filas).toHaveCount(2);
    await expect(filas.nth(0)).toContainText('Bujía NGK');
    await expect(filas.nth(1)).toContainText('Cable de embrague');
  });

  test('desactivar y reactivar con confirmacion y toggle de inactivos', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_REPUESTOS);
    const api = await mockCatalogo(page, { productos: LEGACY });
    await page.goto('/#/productos');

    const filas = page.locator('.fila');
    const modal = page.locator('.modal');
    await page.locator('.fila', { hasText: 'Cable de embrague' }).getByRole('button', { name: 'Desactivar' }).click();
    await expect(modal).toContainText('¿Desactivar "Cable de embrague"?');
    await modal.getByRole('button', { name: 'Desactivar' }).click();
    await expect(filas).toHaveCount(2);

    await page.getByLabel('Mostrar inactivos').check();
    await expect(filas).toHaveCount(4);
    await expect(page.locator('.fila', { hasText: 'Cable de embrague' })).toContainText('Inactivo');

    const vieja = page.locator('.fila', { hasText: 'Pastilla vieja' });
    await vieja.getByRole('button', { name: 'Reactivar' }).click();
    await modal.getByRole('button', { name: 'Reactivar' }).click();
    await expect(vieja.getByRole('button', { name: 'Desactivar' })).toBeVisible();
    await page.getByLabel('Mostrar inactivos').uncheck();
    await expect(filas).toHaveCount(3);

    expect(api.llamadas).toEqual([
      { metodo: 'PATCH', ruta: '/productos/2', body: { activo: false } },
      { metodo: 'PATCH', ruta: '/productos/4', body: { activo: true } },
    ]);
  });

  test('sin categorias: avisa, enlaza a Categorias y deja crear sin subcategoria', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT_POLLERIA);
    const api = await mockCatalogo(page, { productos: [], cats: [], subs: [] });
    await page.goto('/#/productos');

    await page.getByRole('button', { name: '+ Nuevo producto' }).click();
    const modal = page.locator('.modal');
    await expect(modal).toContainText('Todavía no hay subcategorías');
    await expect(modal.getByRole('link', { name: 'Crear categorías' })).toHaveAttribute('href', '#/categorias');
    await expect(campo(page, 'Subcategoría').locator('option')).toHaveCount(1);

    await campo(page, 'Nombre').fill('Alitas');
    await campo(page, 'Precio').fill('1800');
    await modal.getByRole('button', { name: 'Guardar' }).click();
    await expect(page.locator('.fila', { hasText: 'Alitas' })).toBeVisible();
    expect(api.llamadas).toEqual([{
      metodo: 'POST', ruta: '/productos/',
      body: {
        nombre: 'Alitas', descripcion: null, precio: '1800.00', unidad: 'unidad', subcategoria_id: null,
        marca: null, medida: null, codigo_barras: null, precio_costo: null, precio_oferta: null, imagen_url: null,
      },
    }]);
  });
});
