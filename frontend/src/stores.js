import { loginRequest, fetchTenantConfig } from './api.js';
import { getItem, setItem, removeItem } from './storage.js';
import { parseRoute, isAllowed, landingFor } from './routes.js';

const SIN_TENANT = { slug: '', nombre: '' };
const SIN_USUARIO = { username: '', nombre_real: '', rol: '', local_id: null };

export function registerStores(Alpine) {
  // El tema se aplica ya al registrar: evita el parpadeo claro/oscuro.
  const oscuro = getItem('theme') === 'dark';
  document.documentElement.dataset.theme = oscuro ? 'dark' : 'light';

  Alpine.store('ui', {
    dark: oscuro,
    passwordAbierto: false, // modal de cambio de contraseña
    toggle() {
      this.dark = !this.dark;
      setItem('theme', this.dark ? 'dark' : 'light');
      document.documentElement.dataset.theme = this.dark ? 'dark' : 'light';
      window.dispatchEvent(new Event('ssi:theme')); // el grafico del Dashboard se redibuja
    },
  });

  Alpine.store('session', {
    ready: false, // false mientras se valida el token guardado
    loaded: false, // true cuando hay sesion y /tenant/config esta cargado
    token: getItem('token'),
    tenant: { ...SIN_TENANT },
    usuario: { ...SIN_USUARIO },
    modules: {},

    async start() {
      if (this.token) {
        try {
          await this.loadConfig();
        } catch {
          this.clear(); // token vencido o backend caido: se vuelve al login
        }
      }
      this.ready = true;
    },
    async loadConfig() {
      const cfg = await fetchTenantConfig();
      this.tenant = cfg.tenant || { ...SIN_TENANT };
      this.usuario = cfg.usuario || { ...SIN_USUARIO };
      this.modules = cfg.modules || {};
      this.loaded = true;
    },
    async login(negocio, username, password) {
      const data = await loginRequest(negocio, username, password);
      this.token = data.access_token;
      setItem('token', data.access_token);
      try {
        await this.loadConfig();
      } catch (e) {
        this.clear();
        throw e;
      }
    },
    // Guarda el token nuevo tras un cambio de clave. Devuelve false si el
    // navegador no pudo persistirlo (storage lleno o bloqueado).
    replaceToken(token) {
      this.token = token;
      setItem('token', token);
      return getItem('token') === token;
    },
    clear() {
      this.token = null;
      this.loaded = false;
      this.tenant = { ...SIN_TENANT };
      this.usuario = { ...SIN_USUARIO };
      this.modules = {};
      removeItem('token');
      Alpine.store('ui').passwordAbierto = false; // un 401 no deja el modal abierto para el próximo login
    },
    logout() {
      this.clear();
    },
  });

  Alpine.store('router', {
    current: parseRoute(location.hash),
    start() {
      window.addEventListener('hashchange', () => this.sync());
      this.sync();
    },
    sync() {
      this.current = parseRoute(location.hash);
      this.guard();
    },
    guard() {
      const s = Alpine.store('session');
      if (!s.ready) return;
      if (!s.loaded) {
        if (this.current !== 'login') this.replace('login');
        return;
      }
      // Sin ruta explicita en la URL: cada rol aterriza en su pagina de inicio.
      const sinRuta = location.hash === '' || location.hash === '#' || location.hash === '#/';
      if (sinRuta || !isAllowed(this.current, s.usuario.rol, s.modules)) {
        this.replace(landingFor(s.usuario.rol, s.modules));
      }
    },
    replace(route) {
      const objetivo = '#/' + route;
      if (location.hash !== objetivo) location.hash = objetivo;
      this.current = route;
    },
  });
}
