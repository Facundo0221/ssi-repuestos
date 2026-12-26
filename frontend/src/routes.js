// Una sola tabla alimenta el menu lateral y el guard de rutas.
//   modules: TODOS tienen que estar ON para el tenant.
//   roles:   si se define, el rol del usuario tiene que estar incluido.
//   group:   si no se define, la ruta no aparece en el menu.
// Mismo contrato que el legacy: Locales pide `locales` e `inventario` (la polleria no lo ve).
export const ROUTES = {
  panel: { title: 'Panel', group: 'Operación', roles: ['root', 'gerente'] },
  ventas: { title: 'Ventas', group: 'Operación', modules: ['ventas'] },
  historial: { title: 'Historial', group: 'Operación', modules: ['ventas'] },
  'cierre-caja': {
    title: 'Cierre de caja',
    group: 'Operación',
    modules: ['ventas', 'cierre_caja'],
    roles: ['root', 'gerente'],
  },
  productos: { title: 'Productos', group: 'Catálogo', modules: ['catalogo'], roles: ['root', 'gerente'] },
  categorias: { title: 'Categorías', group: 'Catálogo', modules: ['catalogo'], roles: ['root', 'gerente'] },
  reportes: { title: 'Reportes', group: 'Gestión', modules: ['ventas', 'reportes'], roles: ['root', 'gerente'] },
  locales: { title: 'Locales', group: 'Gestión', modules: ['locales', 'inventario'], roles: ['root', 'gerente'] },
  usuarios: { title: 'Usuarios', group: 'Gestión', modules: ['usuarios'], roles: ['root'] },
  // Destino de ultimo recurso: usuario sin ninguna seccion habilitada. No aparece en el menu.
  'sin-acceso': { title: 'Sin acceso' },
};

export const GROUPS = ['Operación', 'Catálogo', 'Gestión'];

export function parseRoute(hash) {
  const limpio = (hash || '').replace(/^#\/?/, '').split('?')[0];
  return limpio || 'panel';
}

export function isAllowed(route, rol, modules) {
  const def = ROUTES[route];
  if (!def) return false;
  if (def.roles && !def.roles.includes(rol)) return false;
  return (def.modules || []).every((m) => modules[m] === true);
}

// Primera ruta permitida: el vendedor prefiere Ventas (como el legacy), el resto el Panel.
// Si no tiene ninguna, 'sin-acceso' (evita dejarlo en una ruta que no puede ver).
export function landingFor(rol, modules) {
  const preferida = rol === 'vendedor' ? 'ventas' : 'panel';
  const candidatas = [preferida, ...Object.keys(ROUTES)];
  return candidatas.find((r) => isAllowed(r, rol, modules)) ?? 'sin-acceso';
}
