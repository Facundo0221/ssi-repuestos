// Una sola tabla alimenta el menu lateral y el guard de rutas.
//   modules: TODOS tienen que estar ON para el tenant.
//   roles:   si se define, el rol del usuario tiene que estar incluido.
// Mismo contrato que el legacy: Locales pide `locales` e `inventario` (la polleria no lo ve).
export const ROUTES = {
  panel: { title: 'Panel', group: 'Operación' },
  ventas: { title: 'Ventas', group: 'Operación', modules: ['ventas'] },
  historial: { title: 'Historial', group: 'Operación', modules: ['ventas'] },
  'cierre-caja': { title: 'Cierre de caja', group: 'Operación', modules: ['ventas', 'cierre_caja'] },
  productos: { title: 'Productos', group: 'Catálogo', modules: ['catalogo'], roles: ['root', 'gerente'] },
  reportes: { title: 'Reportes', group: 'Gestión', modules: ['ventas', 'reportes'], roles: ['root', 'gerente'] },
  locales: { title: 'Locales', group: 'Gestión', modules: ['locales', 'inventario'], roles: ['root', 'gerente'] },
  usuarios: { title: 'Usuarios', group: 'Gestión', modules: ['usuarios'], roles: ['root'] },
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

// El vendedor aterriza en Ventas (como el legacy); si no la tiene, en el Panel.
export function landingFor(rol, modules) {
  const home = rol === 'vendedor' ? 'ventas' : 'panel';
  return isAllowed(home, rol, modules) ? home : 'panel';
}
