import { test, expect, Page } from '@playwright/test';
import { config, json, conSesion, mockConfig } from './helpers';

type Cat = { id: number; nombre: string };
type Sub = { id: number; nombre: string; categoria_id: number };
type Llamada = { metodo: string; ruta: string; body: unknown };

const ROOT = config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'root', nombreReal: 'Facundo' });
const VENDEDOR = config({ slug: 'motorepuesto', nombre: 'MotorRepuesto', rol: 'vendedor' });

const CATS: Cat[] = [{ id: 1, nombre: 'Motor' }, { id: 2, nombre: 'Frenos' }];
const SUBS: Sub[] = [
  { id: 11, nombre: 'Motor 110', categoria_id: 1 },
  { id: 12, nombre: 'Motor 150', categoria_id: 1 },
];
const CON_PRODUCTOS = 'No se puede eliminar: tiene 2 producto(s), incluidos los desactivados';

// Backend simulado y con estado: devuelve las llamadas que no son GET para poder verificarlas.
// `conProductos` lista lo que el backend rechaza con 400: 'cat:<id>' o 'sub:<id>'.
async function mockCategorias(page: Page, o: { cats?: Cat[]; subs?: Sub[]; conProductos?: string[] } = {}) {
  const cats = (o.cats ?? CATS).map(c => ({ ...c }));
  let subs = (o.subs ?? SUBS).map(x => ({ ...x }));
  const bloqueadas = o.conProductos ?? [];
  const llamadas: Llamada[] = [];
  let siguiente = 100;

  await page.route(/\/api\/categorias\//, r => {
    const req = r.request();
    const ruta = new URL(req.url()).pathname.replace(/^\/api/, '');
    const metodo = req.method();
    const crudo = req.postData();
    const body = crudo ? JSON.parse(crudo) : null;
    if (metodo !== 'GET') llamadas.push({ metodo, ruta, body });

    const subsDe = ruta.match(/^\/categorias\/(\d+)\/subcategorias$/);
    const sub = ruta.match(/^\/categorias\/subcategorias\/(\d+)$/);
    const cat = ruta.match(/^\/categorias\/(\d+)$/);

    if (metodo === 'GET' && ruta === '/categorias/') return r.fulfill(json(200, cats));
    if (metodo === 'GET' && subsDe) {
      return r.fulfill(json(200, subs.filter(s => s.categoria_id === Number(subsDe[1]))));
    }
    if (metodo === 'POST' && ruta === '/categorias/') {
      const nueva = { id: siguiente++, nombre: (body as { nombre: string }).nombre };
      cats.push(nueva);
      return r.fulfill(json(201, nueva));
    }
    if (metodo === 'POST' && ruta === '/categorias/subcategorias') {
      const b = body as { nombre: string; categoria_id: number };
      const nueva = { id: siguiente++, nombre: b.nombre, categoria_id: b.categoria_id };
      subs.push(nueva);
      return r.fulfill(json(201, nueva));
    }
    if (metodo === 'PATCH' && sub) {
      const s = subs.find(x => x.id === Number(sub[1]));
      if (s) s.nombre = (body as { nombre: string }).nombre;
      return r.fulfill(json(200, s));
    }
    if (metodo === 'PATCH' && cat) {
      const c = cats.find(x => x.id === Number(cat[1]));
      if (c) c.nombre = (body as { nombre: string }).nombre;
      return r.fulfill(json(200, c));
    }
    if (metodo === 'DELETE' && sub) {
      if (bloqueadas.includes(`sub:${sub[1]}`)) return r.fulfill(json(400, { detail: CON_PRODUCTOS }));
      subs = subs.filter(x => x.id !== Number(sub[1]));
      return r.fulfill({ status: 204 });
    }
    if (metodo === 'DELETE' && cat) {
      if (bloqueadas.includes(`cat:${cat[1]}`)) return r.fulfill(json(400, { detail: CON_PRODUCTOS }));
      const id = Number(cat[1]);
      cats.splice(cats.findIndex(x => x.id === id), 1);
      subs = subs.filter(x => x.categoria_id !== id);
      return r.fulfill({ status: 204 });
    }
    return r.fulfill(json(404, { detail: 'sin mock' }));
  });
  return { llamadas };
}

test.describe('B3.1: Categorias', () => {
  test('lista ordenada con subcategorias, link activo y sin errores de pagina', async ({ page }) => {
    const problemas: string[] = [];
    page.on('console', m => {
      if (m.type() === 'error' && m.text().includes('Content Security Policy')) problemas.push(m.text());
    });
    page.on('pageerror', e => problemas.push(String(e)));

    await conSesion(page);
    await mockConfig(page, ROOT);
    await mockCategorias(page);
    await page.goto('/#/categorias');

    const tarjetas = page.locator('.cat-card');
    await expect(tarjetas).toHaveCount(2);
    await expect(tarjetas.nth(0).locator('h2')).toHaveText('Frenos');
    await expect(tarjetas.nth(1).locator('h2')).toHaveText('Motor');
    await expect(tarjetas.nth(1).locator('.sub-item')).toHaveText([/Motor 110/, /Motor 150/]);
    await expect(tarjetas.nth(0)).toContainText('Sin subcategorías');
    await expect(page.locator('.sidebar a', { hasText: 'Categorías' })).toHaveClass(/active/);
    expect(problemas, problemas.join(' | ')).toEqual([]);
  });

  test('sin categorias muestra el estado vacio', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    await mockCategorias(page, { cats: [], subs: [] });
    await page.goto('/#/categorias');

    await expect(page.locator('.cat-vacio')).toContainText('Sin categorías');
    await expect(page.locator('.cat-card')).toHaveCount(0);
  });

  test('crear categoria y subcategoria', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockCategorias(page);
    await page.goto('/#/categorias');

    await page.getByRole('button', { name: '+ Nueva categoría' }).click();
    const modal = page.locator('.modal');
    await expect(modal.getByRole('heading', { name: 'Nueva categoría' })).toBeVisible();
    await expect(modal.getByRole('button', { name: 'Guardar' })).toBeDisabled();
    await modal.getByLabel('Nombre').fill('Transmisión');
    await expect(modal.getByRole('button', { name: 'Guardar' })).toBeEnabled();
    await modal.getByRole('button', { name: 'Guardar' }).click();
    await expect(modal).toHaveCount(0);

    const nueva = page.locator('.cat-card', { hasText: 'Transmisión' });
    await expect(nueva).toBeVisible();
    await nueva.getByRole('button', { name: '+ Subcategoría' }).click();
    await expect(modal).toContainText('En Transmisión');
    await modal.getByLabel('Nombre').fill('Caja');
    await modal.getByRole('button', { name: 'Guardar' }).click();
    await expect(nueva.locator('.sub-item')).toHaveText([/Caja/]);

    expect(api.llamadas).toEqual([
      { metodo: 'POST', ruta: '/categorias/', body: { nombre: 'Transmisión' } },
      { metodo: 'POST', ruta: '/categorias/subcategorias', body: { nombre: 'Caja', categoria_id: 100 } },
    ]);
  });

  test('editar el nombre de una categoria y de una subcategoria', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockCategorias(page);
    await page.goto('/#/categorias');

    const modal = page.locator('.modal');
    const campo = modal.getByLabel('Nombre');
    const motor = page.locator('.cat-card', { hasText: 'Motor' });
    await motor.locator('button[data-tipo="categoria"]', { hasText: 'Editar' }).click();
    await expect(modal.getByRole('heading', { name: 'Editar categoría' })).toBeVisible();
    await expect(campo).toHaveValue('Motor');
    await campo.fill('Motor y transmisión');
    await modal.getByRole('button', { name: 'Guardar' }).click();
    await expect(page.locator('.cat-card h2', { hasText: 'Motor y transmisión' })).toBeVisible();

    await page.locator('.sub-item', { hasText: 'Motor 110' }).getByRole('button', { name: 'Editar' }).click();
    await expect(modal.getByRole('heading', { name: 'Editar subcategoría' })).toBeVisible();
    await expect(campo).toHaveValue('Motor 110');
    await campo.fill('Motor 125');
    await modal.getByRole('button', { name: 'Guardar' }).click();
    await expect(page.locator('.sub-item')).toHaveText([/Motor 125/, /Motor 150/]);

    expect(api.llamadas).toEqual([
      { metodo: 'PATCH', ruta: '/categorias/1', body: { nombre: 'Motor y transmisión' } },
      { metodo: 'PATCH', ruta: '/categorias/subcategorias/11', body: { nombre: 'Motor 125' } },
    ]);
  });

  test('eliminar: sin productos funciona; con productos muestra el 400 y no borra', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, ROOT);
    const api = await mockCategorias(page, { conProductos: ['cat:1', 'sub:12'] });
    await page.goto('/#/categorias');

    const confirmar = page.locator('.modal');
    const eliminar = confirmar.getByRole('button', { name: 'Eliminar' });

    // Categoria sin productos: confirmacion y desaparece.
    const frenos = page.locator('.cat-card', { hasText: 'Frenos' });
    await frenos.locator('button[data-tipo="categoria"]', { hasText: 'Eliminar' }).click();
    await expect(confirmar).toContainText('¿Eliminar la categoría "Frenos"?');
    await eliminar.click();
    await expect(page.locator('.cat-card')).toHaveCount(1);
    await expect(page.locator('.cat-card h2')).toHaveText('Motor');

    // Categoria con productos: error visible, sigue existiendo.
    const motor = page.locator('.cat-card', { hasText: 'Motor' });
    await motor.locator('button[data-tipo="categoria"]', { hasText: 'Eliminar' }).click();
    await expect(confirmar).toContainText('Se eliminan también sus subcategorías');
    await eliminar.click();
    await expect(confirmar).toContainText('No se puede eliminar: tiene 2 producto(s)');
    await confirmar.getByRole('button', { name: 'Cancelar' }).click();
    await expect(confirmar).toHaveCount(0);
    await expect(page.locator('.cat-card')).toHaveCount(1);

    // Subcategoria con productos: error. Subcategoria libre: se elimina.
    await page.locator('.sub-item', { hasText: 'Motor 150' }).getByRole('button', { name: 'Eliminar' }).click();
    await eliminar.click();
    await expect(confirmar).toContainText('No se puede eliminar');
    await confirmar.getByRole('button', { name: 'Cancelar' }).click();
    await page.locator('.sub-item', { hasText: 'Motor 110' }).getByRole('button', { name: 'Eliminar' }).click();
    await eliminar.click();
    await expect(page.locator('.sub-item')).toHaveText([/Motor 150/]);

    expect(api.llamadas).toEqual([
      { metodo: 'DELETE', ruta: '/categorias/2', body: null },
      { metodo: 'DELETE', ruta: '/categorias/1', body: null },
      { metodo: 'DELETE', ruta: '/categorias/subcategorias/12', body: null },
      { metodo: 'DELETE', ruta: '/categorias/subcategorias/11', body: null },
    ]);
  });

  test('un vendedor no ve el menu ni entra por la URL', async ({ page }) => {
    await conSesion(page);
    await mockConfig(page, VENDEDOR);
    await mockCategorias(page);
    await page.goto('/#/categorias');

    await expect(page).toHaveURL(/#\/ventas/);
    await expect(page.locator('.sidebar a', { hasText: 'Categorías' })).toHaveCount(0);
  });
});
