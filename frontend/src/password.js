import { cambiarPassword } from './api.js';

const MINIMO = 8;
const MAX_BYTES = 72; // limite de bcrypt en el backend

function bytesUtf8(texto) {
  let n = 0;
  for (const ch of texto) {
    const c = ch.codePointAt(0);
    n += c < 0x80 ? 1 : c < 0x800 ? 2 : c < 0x10000 ? 3 : 4;
  }
  return n;
}

export function registerPassword(Alpine) {
  Alpine.data('passwordModal', () => ({
    actual: '',
    nueva: '',
    confirmar: '',
    error: '',
    guardando: false,
    hecho: false,

    init() {
      // El modal lo abre el boton de la barra (flag en el store ui).
      this.$watch(
        () => this.$store.ui.passwordAbierto,
        (abierto) => {
          if (!abierto) return;
          this.limpiar();
          this.$nextTick(() => {
            const campo = this.$refs.campoActual;
            if (campo) campo.focus();
          });
        },
      );
    },
    get abierto() {
      return this.$store.ui.passwordAbierto;
    },
    get pendiente() {
      return !this.hecho;
    },
    get hayError() {
      return this.error !== '';
    },
    get noPuedeGuardar() {
      return this.guardando || this.actual === '' || this.nueva === '' || this.confirmar === '';
    },
    get textoBoton() {
      return this.guardando ? 'Guardando…' : 'Cambiar contraseña';
    },
    limpiar() {
      this.actual = '';
      this.nueva = '';
      this.confirmar = '';
      this.error = '';
      this.hecho = false;
    },
    cerrar() {
      if (this.guardando) return;
      this.$store.ui.passwordAbierto = false;
      this.limpiar();
    },
    validar() {
      if (this.nueva.length < MINIMO) return `La contraseña nueva debe tener al menos ${MINIMO} caracteres`;
      if (bytesUtf8(this.nueva) > MAX_BYTES) return `La contraseña nueva no puede superar los ${MAX_BYTES} bytes`;
      if (this.nueva === this.actual) return 'La contraseña nueva debe ser distinta de la actual';
      if (this.nueva !== this.confirmar) return 'La confirmación no coincide con la contraseña nueva';
      return '';
    },
    async guardar() {
      if (this.guardando) return;
      const problema = this.validar();
      if (problema) {
        this.error = problema;
        return;
      }
      this.error = '';
      this.guardando = true;
      try {
        const res = await cambiarPassword(this.actual, this.nueva);
        // El token viejo ya no vale: el nuevo se guarda ANTES de mostrar el exito.
        if (!this.$store.session.replaceToken(res.access_token)) {
          this.error =
            'Tu contraseña se cambió, pero este navegador no pudo guardar la sesión. Salí y volvé a entrar con la contraseña nueva.';
          return;
        }
        this.actual = '';
        this.nueva = '';
        this.confirmar = '';
        this.hecho = true;
      } catch (e) {
        // 400 (actual incorrecta) y 422 se muestran en el modal; un 401 ya cerró la sesion.
        this.error = e.message || 'No se pudo cambiar la contraseña';
      } finally {
        this.guardando = false;
      }
    },
  }));
}
