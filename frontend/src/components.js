import { ROUTES, GROUPS, isAllowed } from './routes.js';
import { getItem, setItem } from './storage.js';

// Build CSP de Alpine: los templates solo usan propiedades y metodos definidos aca
// (nada de negaciones, objetos ni arrows inline).
export function registerComponents(Alpine) {
  Alpine.data('app', () => ({
    get showBoot() {
      return !this.$store.session.ready;
    },
    get showLogin() {
      const s = this.$store.session;
      return s.ready && !s.loaded;
    },
    get showShell() {
      const s = this.$store.session;
      return s.ready && s.loaded;
    },
  }));

  Alpine.data('loginForm', () => ({
    negocio: getItem('negocio') || '',
    username: '',
    password: '',
    error: '',
    loading: false,
    get idle() {
      return !this.loading;
    },
    get hasError() {
      return this.error !== '';
    },
    async submit() {
      if (this.loading) return;
      this.loading = true;
      this.error = '';
      try {
        const negocio = this.negocio.trim().toLowerCase();
        await this.$store.session.login(negocio, this.username, this.password);
        setItem('negocio', negocio);
        this.password = '';
        this.$store.router.guard();
      } catch (e) {
        this.error = e.message || 'No se pudo iniciar sesión';
      } finally {
        this.loading = false;
      }
    },
  }));

  Alpine.data('shell', () => ({
    get title() {
      const def = ROUTES[this.$store.router.current];
      return def ? def.title : '';
    },
    get breadcrumb() {
      return `${this.$store.session.tenant.slug} / ${this.title}`;
    },
    get tenantNombre() {
      return this.$store.session.tenant.nombre;
    },
    get themeLabel() {
      return this.$store.ui.dark ? 'Claro' : 'Oscuro';
    },
    get isPanel() {
      return this.$store.router.current === 'panel';
    },
    get isCategorias() {
      return this.$store.router.current === 'categorias';
    },
    get isProductos() {
      return this.$store.router.current === 'productos';
    },
    get isVentas() {
      return this.$store.router.current === 'ventas';
    },
    get isHistorial() {
      return this.$store.router.current === 'historial';
    },
    get isCierre() {
      return this.$store.router.current === 'cierre-caja';
    },
    get isUsuarios() {
      return this.$store.router.current === 'usuarios';
    },
    get isPlaceholder() {
      return (
        !this.isPanel &&
        !this.isCategorias &&
        !this.isProductos &&
        !this.isVentas &&
        !this.isHistorial &&
        !this.isCierre &&
        !this.isUsuarios
      );
    },
    get placeholderText() {
      return this.$store.router.current === 'sin-acceso'
        ? 'Tu usuario no tiene secciones habilitadas. Pedile al administrador que revise tus permisos.'
        : 'Sección en construcción.';
    },
    // Los items prohibidos no se renderizan (no alcanza con ocultarlos).
    get visibleGroups() {
      const s = this.$store.session;
      const actual = this.$store.router.current;
      return GROUPS.map((label) => ({
        label,
        items: Object.entries(ROUTES)
          .filter(([nombre, def]) => def.group === label && isAllowed(nombre, s.usuario.rol, s.modules))
          .map(([nombre, def]) => ({
            route: nombre,
            label: def.title,
            href: '#/' + nombre,
            cls: actual === nombre ? 'active' : '',
          })),
      })).filter((g) => g.items.length > 0);
    },
    toggleTheme() {
      this.$store.ui.toggle();
    },
    abrirPassword() {
      this.$store.ui.passwordAbierto = true;
    },
    logout() {
      this.$store.session.logout();
      this.$store.router.guard();
    },
  }));
}
