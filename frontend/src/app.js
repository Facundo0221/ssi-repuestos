const TEMA_KEY = 'theme';

function leerTemaOscuro() {
  try {
    return localStorage.getItem(TEMA_KEY) === 'dark';
  } catch {
    return false;
  }
}

function guardarTema(oscuro) {
  try {
    localStorage.setItem(TEMA_KEY, oscuro ? 'dark' : 'light');
  } catch {
    // Sin storage disponible: el tema no persiste, pero la app sigue andando.
  }
}

function aplicarTema(oscuro) {
  document.documentElement.dataset.theme = oscuro ? 'dark' : 'light';
}

function rutaActual() {
  return location.hash.replace(/^#\/?/, '') || 'login';
}

export function registerApp(Alpine) {
  const oscuro = leerTemaOscuro();
  aplicarTema(oscuro); // antes del primer render: evita el parpadeo claro/oscuro

  Alpine.store('ui', {
    dark: oscuro,
    toggle() {
      this.dark = !this.dark;
      guardarTema(this.dark);
      aplicarTema(this.dark);
    },
  });

  // Build CSP de Alpine: los templates solo referencian propiedades y metodos de aca.
  Alpine.data('app', () => ({
    title: 'Panel SSI',
    route: rutaActual(),
    init() {
      window.addEventListener('hashchange', () => {
        this.route = rutaActual();
      });
    },
    toggleTheme() {
      this.$store.ui.toggle();
    },
  }));
}
