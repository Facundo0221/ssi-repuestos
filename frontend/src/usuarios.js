import { fetchUsuarios, crearUsuario, editarUsuario, fetchLocales } from './api.js';

const ROLES = { root: 'Root', gerente: 'Gerente', vendedor: 'Vendedor' };
const MIN_PASSWORD = 8;
const MAX_PASSWORD_BYTES = 72;

const bytes = (s) => new TextEncoder().encode(s).length;
const porUsername = (a, b) => a.username.localeCompare(b.username, 'es-AR');

// Pantalla Usuarios (B7). Solo root (el backend exige require_root en todo /usuarios).
// Reglas del backend que la pantalla respeta para no ofrecer lo que va a rechazar:
//  - otro root es intocable (403): sin Editar ni Desactivar en su fila;
//  - uno mismo: si el PATCH trae la CLAVE rol/activo/local_id/password da 403, aunque no cambie;
//    por eso en self-edit el payload lleva solo nombre_real;
//  - no se asigna rol root; el username no se edita; no hay DELETE (se desactiva con PATCH activo).
// "Soy yo" se detecta por username: /tenant/config no trae id.
// Los templates CSP no admiten argumentos: las banderas por fila se calculan en vista().
export function registerUsuarios(Alpine) {
  Alpine.data('usuarios', () => ({
    lista: [],
    locales: [],
    loading: true,
    error: '',
    filtroRol: '',
    filtroLocal: '',
    verInactivos: false,

    modal: null, // { modo: 'crear' | 'editar', id, original, esYo }
    fUsername: '',
    fNombre: '',
    fPassword: '',
    fRol: 'vendedor',
    fLocal: '',
    guardando: false,
    errorModal: '',

    confirmar: null, // { id, username, activar }
    errorConfirmar: '',

    init() {
      this.cargar(false);
    },

    async cargar(silencioso) {
      if (!silencioso) this.loading = true;
      this.error = '';
      try {
        const pedidos = [fetchUsuarios()];
        if (this.localesOn) pedidos.push(fetchLocales().catch(() => []));
        const [us, locs] = await Promise.all(pedidos);
        this.lista = us;
        this.locales = locs || [];
      } catch (e) {
        this.error = e.message || 'No se pudieron cargar los usuarios';
      } finally {
        this.loading = false;
      }
    },

    // ── contexto ──
    get localesOn() {
      return this.$store.session.modules.locales === true;
    },
    get miUsername() {
      return this.$store.session.usuario.username;
    },
    get hayLocales() {
      return this.locales.length > 0;
    },
    get hayVariosLocales() {
      return this.locales.length > 1;
    },

    // ── listado ──
    nombreLocal(id) {
      if (id === null || id === undefined) return 'Sin local';
      const l = this.locales.find((x) => x.id === id);
      return l ? l.nombre : `Local #${id}`;
    },
    vista(u) {
      const esYo = u.username === this.miUsername;
      const otroRoot = u.rol === 'root' && !esYo;
      return {
        id: u.id,
        username: u.username,
        nombre: u.nombre_real || '—',
        rolTexto: ROLES[u.rol] || u.rol,
        localNombre: this.nombreLocal(u.local_id),
        inactivo: !u.activo,
        esYo,
        puedeEditar: !otroRoot,
        puedeDesactivar: u.activo && !esYo && !otroRoot,
        puedeReactivar: !u.activo && !esYo && !otroRoot,
      };
    },
    get filtradas() {
      return this.lista
        .filter((u) => {
          if (!this.verInactivos && !u.activo) return false;
          if (this.filtroRol !== '' && u.rol !== this.filtroRol) return false;
          if (this.filtroLocal !== '' && String(u.local_id) !== this.filtroLocal) return false;
          return true;
        })
        .sort(porUsername);
    },
    get filas() {
      return this.filtradas.map((u) => this.vista(u));
    },
    get hayError() {
      return this.error !== '';
    },
    get vacio() {
      return !this.loading && this.error === '' && this.filas.length === 0;
    },
    get hayTabla() {
      return !this.loading && this.error === '' && this.filas.length > 0;
    },
    get opcionesFiltroLocal() {
      const base = [{ id: '', nombre: 'Todos', selected: this.filtroLocal === '' }];
      for (const l of this.locales) {
        base.push({ id: String(l.id), nombre: l.nombre, selected: this.filtroLocal === String(l.id) });
      }
      return base;
    },
    cambioFiltroLocal(ev) {
      this.filtroLocal = ev.target.value;
    },

    // ── modal crear / editar ──
    get modalAbierto() {
      return this.modal !== null;
    },
    get modalCrear() {
      return this.modal !== null && this.modal.modo === 'crear';
    },
    get modalEditar() {
      return this.modal !== null && this.modal.modo === 'editar';
    },
    get modalTitulo() {
      return this.modalCrear ? 'Nuevo usuario' : 'Editar usuario';
    },
    get esYo() {
      return this.modal !== null && this.modal.esYo;
    },
    get passwordVisible() {
      return !this.esYo;
    },
    get rolEditable() {
      return !this.esYo;
    },
    get localEditable() {
      return !this.esYo && this.hayLocales;
    },
    get labelPassword() {
      return this.modalCrear ? 'Contraseña' : 'Nueva contraseña (opcional)';
    },
    get avisoReset() {
      return this.modalEditar && !this.esYo;
    },
    get opcionesRol() {
      return [
        { id: 'gerente', nombre: 'Gerente', selected: this.fRol === 'gerente' },
        { id: 'vendedor', nombre: 'Vendedor', selected: this.fRol === 'vendedor' },
      ];
    },
    get opcionesLocal() {
      const base = [{ id: '', nombre: 'Sin local', selected: this.fLocal === '' }];
      const actual = this.modal && this.modal.original ? this.modal.original.local_id : null;
      for (const l of this.locales) {
        if (l.activo === false && l.id !== actual) continue;
        base.push({ id: String(l.id), nombre: l.nombre, selected: this.fLocal === String(l.id) });
      }
      return base;
    },
    cambioRol(ev) {
      this.fRol = ev.target.value;
    },
    cambioLocal(ev) {
      this.fLocal = ev.target.value;
    },

    // El local es obligatorio para un vendedor nuevo, o al pasar a vendedor (regla de UI: el backend no la exige).
    get localRequerido() {
      if (!this.localEditable || this.fRol !== 'vendedor') return false;
      return this.modalCrear || this.fRol !== this.modal.original.rol;
    },
    get nombreVaciado() {
      return this.modalEditar && !!this.modal.original.nombre_real && this.fNombre.trim() === '';
    },
    get mensajeForm() {
      if (!this.modal) return '';
      if (this.passwordVisible && this.fPassword !== '') {
        if (this.fPassword.length < MIN_PASSWORD) {
          return `La contraseña debe tener al menos ${MIN_PASSWORD} caracteres.`;
        }
        if (bytes(this.fPassword) > MAX_PASSWORD_BYTES) {
          return `La contraseña es demasiado larga (máximo ${MAX_PASSWORD_BYTES} bytes).`;
        }
      }
      if (this.nombreVaciado) return 'El nombre no puede quedar vacío.';
      if (this.localRequerido && this.fLocal === '' && (this.modalEditar || this.fUsername.trim() !== '')) {
        return 'Local requerido para vendedor.';
      }
      return '';
    },
    get hayMensajeForm() {
      return this.mensajeForm !== '';
    },
    // Solo lo que cambió. En self-edit, unicamente nombre_real (el backend rechaza el resto aunque no cambie).
    cuerpoEdicion() {
      const o = this.modal.original;
      const c = {};
      const nombre = this.fNombre.trim();
      if (nombre !== '' && nombre !== (o.nombre_real || '')) c.nombre_real = nombre;
      if (this.modal.esYo) return c;
      if (this.fRol !== o.rol) c.rol = this.fRol;
      if (this.localEditable) {
        const nuevo = this.fLocal === '' ? null : Number(this.fLocal);
        if (nuevo !== (o.local_id ?? null)) c.local_id = nuevo;
      }
      if (this.fPassword !== '') c.password = this.fPassword;
      return c;
    },
    get completo() {
      if (!this.modal) return false;
      if (this.modalCrear) return this.fUsername.trim() !== '' && this.fPassword !== '';
      return Object.keys(this.cuerpoEdicion()).length > 0;
    },
    get puedeGuardar() {
      return !this.guardando && this.completo && this.mensajeForm === '';
    },
    get noPuedeGuardar() {
      return !this.puedeGuardar;
    },
    get modalBoton() {
      if (this.guardando) return 'Guardando…';
      return this.modalCrear ? 'Crear usuario' : 'Guardar';
    },
    get hayErrorModal() {
      return this.errorModal !== '';
    },

    enfocar() {
      this.$nextTick(() => {
        const el = this.$refs.campoUsername || this.$refs.campoNombre;
        if (el) el.focus();
      });
    },
    abrirCrear() {
      this.fUsername = '';
      this.fNombre = '';
      this.fPassword = '';
      this.fRol = 'vendedor';
      this.fLocal = this.locales.length === 1 ? String(this.locales[0].id) : '';
      this.errorModal = '';
      this.modal = { modo: 'crear', id: null, original: null, esYo: false };
      this.enfocar();
    },
    abrirEditar(ev) {
      const id = Number(ev.currentTarget.dataset.id);
      const u = this.lista.find((x) => x.id === id);
      if (!u) return;
      const esYo = u.username === this.miUsername;
      if (u.rol === 'root' && !esYo) return;
      this.fUsername = u.username;
      this.fNombre = u.nombre_real || '';
      this.fPassword = '';
      this.fRol = u.rol;
      this.fLocal = u.local_id === null || u.local_id === undefined ? '' : String(u.local_id);
      this.errorModal = '';
      this.modal = { modo: 'editar', id: u.id, original: u, esYo };
      this.enfocar();
    },
    cerrarModal() {
      if (this.guardando) return;
      this.modal = null;
      this.fPassword = '';
    },
    async guardar() {
      if (!this.puedeGuardar) return;
      const m = this.modal;
      this.guardando = true;
      this.errorModal = '';
      try {
        if (m.modo === 'crear') {
          const c = { username: this.fUsername.trim(), password: this.fPassword, rol: this.fRol };
          const nombre = this.fNombre.trim();
          if (nombre !== '') c.nombre_real = nombre;
          if (this.localEditable && this.fLocal !== '') c.local_id = Number(this.fLocal);
          await crearUsuario(c);
        } else {
          await editarUsuario(m.id, this.cuerpoEdicion());
        }
        this.modal = null;
        this.fPassword = '';
        await this.cargar(true);
      } catch (e) {
        this.errorModal = e.message || 'No se pudo guardar';
      } finally {
        this.guardando = false;
      }
    },

    // ── desactivar / reactivar (PATCH activo; no hay DELETE) ──
    pedirCambio(ev) {
      const el = ev.currentTarget;
      const id = Number(el.dataset.id);
      const u = this.lista.find((x) => x.id === id);
      if (!u) return;
      this.confirmar = { id, username: u.username, activar: el.dataset.activar === 'true' };
      this.errorConfirmar = '';
    },
    cancelarConfirmar() {
      if (this.guardando) return;
      this.confirmar = null;
    },
    get confirmAbierto() {
      return this.confirmar !== null;
    },
    get confirmTitulo() {
      if (!this.confirmar) return '';
      return this.confirmar.activar ? 'Reactivar usuario' : 'Desactivar usuario';
    },
    get confirmTexto() {
      const c = this.confirmar;
      if (!c) return '';
      if (c.activar) return `¿Reactivar a "${c.username}"? Podrá volver a iniciar sesión.`;
      return `¿Desactivar a "${c.username}"? Ya no podrá iniciar sesión. Sus ventas y su historial se conservan.`;
    },
    get confirmBoton() {
      if (!this.confirmar) return '';
      return this.confirmar.activar ? 'Reactivar' : 'Desactivar';
    },
    get confirmCls() {
      return this.confirmar && this.confirmar.activar ? 'btn-primary' : 'btn-danger';
    },
    get hayErrorConfirmar() {
      return this.errorConfirmar !== '';
    },
    async confirmarCambio() {
      const c = this.confirmar;
      if (!c || this.guardando) return;
      this.guardando = true;
      this.errorConfirmar = '';
      try {
        await editarUsuario(c.id, { activo: c.activar });
        this.confirmar = null;
        await this.cargar(true);
      } catch (e) {
        this.errorConfirmar = e.message || 'No se pudo completar la acción';
      } finally {
        this.guardando = false;
      }
    },
    cerrarTodo() {
      if (this.confirmar) this.cancelarConfirmar();
      else this.cerrarModal();
    },
  }));
}
