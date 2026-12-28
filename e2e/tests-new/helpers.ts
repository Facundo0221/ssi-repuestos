import { Page } from '@playwright/test';

export const TOKEN_KEY = 'ssi.token';

const LEGACY_ON = [
  'usuarios', 'auditoria', 'catalogo', 'locales', 'inventario', 'ventas', 'cierre_caja',
  'reportes', 'medios_pago', 'historial_precios', 'importacion', 'compatibilidades',
];
const PROXIMOS = [
  'campos_personalizados', 'clientes', 'codigo_barras', 'ofertas',
  'proveedores_compras', 'variantes', 'vencimientos_lotes', 'venta_por_peso',
];

export function config(o: {
  slug: string; nombre: string; rol: string; nombreReal?: string | null; off?: string[]; localId?: number | null;
  username?: string;
}) {
  const off = o.off ?? [];
  const modules: Record<string, boolean> = {};
  for (const m of LEGACY_ON) modules[m] = !off.includes(m);
  for (const m of PROXIMOS) modules[m] = false;
  return {
    tenant: { slug: o.slug, nombre: o.nombre },
    modules,
    usuario: { username: o.username ?? 'u', nombre_real: o.nombreReal ?? null, rol: o.rol, local_id: o.localId ?? null },
  };
}

export const json = (status: number, body: unknown) => ({
  status, contentType: 'application/json', body: JSON.stringify(body),
});

// Token ya guardado antes de que cargue la app (cada navegacion arranca de cero).
export async function conSesion(page: Page) {
  await page.addInitScript(k => localStorage.setItem(k, 'fake-jwt'), TOKEN_KEY);
}

export async function mockConfig(page: Page, cfg: unknown) {
  await page.route('**/api/tenant/config', r => r.fulfill(json(200, cfg)));
}
