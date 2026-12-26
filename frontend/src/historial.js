import { fetchVentasLocal, anularVenta, fetchLocales } from './api.js';
import { money } from './format.js';

const ZONA = 'America/Argentina/Buenos_Aires';
const LIMITE = 200; // maximo que acepta el backend por pagina
const MEDIOS = {
  efectivo: 'Efectivo',
  transferencia: 'Transferencia',
  debito: 'Débito',
  credito: 'Crédito',
  qr: 'QR',
};

// YYYY-MM-DD del dia de hoy en Buenos Aires (es el dia que usa el backend para filtrar).
function hoyBA() {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: ZONA,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date());
}

// Un instante sin zona ("2026-12-24T18:20:00") es UTC: sin esto el navegador lo leeria como hora local.
function aFecha(iso) {
  if (!iso) return null;
  const t = String(iso);
  const conZona = /T[\d:.]+(Z|[+-]\d{2}:?\d{2})$/.test(t);
  const d = new Date(conZona ? t : `${t}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}
function fechaHora(iso) {
  const d = aFecha(iso);
  if (!d) return '';
  return d.toLocaleString('es-AR', {
    timeZone: ZONA,
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}
const cantidadVista = (c) => Number(c).toLocaleString('es-AR', { maximumFractionDigits: 3 });

function esErrorDeRed(e) {
  if (e instanceof TypeError) return true;
  return /failed to fetch|networkerror|load failed|network request failed/i.test(String((e && e.message) || ''));
}

// Historial de ventas (B5b). Los botones llevan data-id y los handlers lo leen del evento
// (el build CSP de Alpine no admite argumentos en los templates).
export function registerHistorial(Alpine) {
  Alpine.data('historial', () => ({
    ventas: [],
    locales: [],
    localesListos: false,
    localSel: '',
    desde: hoyBA(),
    hasta: hoyBA(),
    verAnuladas: false,
    loading: true,
    error: '',
    exito: '',
    abiertas: {}, // id de venta -> true (detalle desplegado)
    pedido: 0, // descarta respuestas viejas si el usuario cambia filtros rapido

    anulando: null, // { id } mientras el modal esta abierto
    motivo: '',
    guardando: false,
    errorAnular: '',

    init() {
      this.arrancar();
    },

    async arrancar() {
      this.error = '';
      if (this.sinLocal) {
        this.loading = false;
        return;
      }
      try {
        await this.cargarLocales();
      } catch (e) {
        this.error = e.message || 'No se pudieron cargar los locales';
        this.loading = false;
        return;
      }
      if (this.sinLocales) {
        this.loading = false;
        return;
      }
      await this.recargar();
    },
    async cargarLocales() {
      try {
        const r = await fetchLocales();
        this.locales = Array.isArray(r) ? r : [];
      } catch (e) {
        if (!this.esVendedor) throw e; // el vendedor solo necesita su local_id
        this.locales = [];
      }
      this.localesListos = true;
      if (!this.esVendedor && this.locales.length > 0 && this.localSel === '') {
        const propio = this.$store.session.usuario.local_id;
        const hay = this.locales.some((l) => l.id === propio);
        this.localSel = String(hay ? propio : this.locales[0].id);
      }
    },
    async recargar() {
      if (this.localId === null) return;
      const n = ++this.pedido;
      this.loading = true;
      this.error = '';
      try {
        const r = await fetchVentasLocal(this.localId, {
          desde: this.desde,
          hasta: this.hasta,
          anuladas: this.verAnuladas,
          limit: LIMITE,
        });
        if (n !== this.pedido) return;
        this.ventas = Array.isArray(r) ? r : [];
      } catch (e) {
        if (n !== this.pedido) return;
        this.error = e.message || 'No se pudo cargar el historial';
      } finally {
        if (n === this.pedido) this.loading = false;
      }
    },
    reintentar() {
      this.arrancar();
    },
    filtrar() {
      this.exito = '';
      this.recargar();
    },
    cambioLocal(ev) {
      this.localSel = ev.target.value;
      this.abiertas = {};
      this.exito = '';
      this.recargar();
    },
    alternar(ev) {
      const id = Number(ev.currentTarget.dataset.id);
      this.abiertas = { ...this.abiertas, [id]: this.abiertas[id] !== true };
    },

    // ── contexto ──
    get mediosOn() {
      return this.$store.session.modules.medios_pago === true;
    },
    get inventarioOn() {
      return this.$store.session.modules.inventario === true;
    },
    get esVendedor() {
      return this.$store.session.usuario.rol === 'vendedor';
    },
    get puedeAnular() {
      const rol = this.$store.session.usuario.rol;
      return rol === 'root' || rol === 'gerente';
    },
    get localId() {
      if (this.esVendedor) {
        const id = this.$store.session.usuario.local_id;
        return id === null || id === undefined ? null : Number(id);
      }
      return this.localSel === '' ? null : Number(this.localSel);
    },
    get sinLocal() {
      return this.esVendedor && this.localId === null;
    },
    get sinLocales() {
      return !this.esVendedor && this.localesListos && this.locales.length === 0;
    },
    get hayLocal() {
      return this.localId !== null && !this.sinLocales;
    },
    get selectorLocal() {
      return !this.esVendedor && this.locales.length > 1;
    },
    get localNombre() {
      const l = this.locales.find((x) => x.id === this.localId);
      return l ? l.nombre : '';
    },
    get hayLocalNombre() {
      return !this.selectorLocal && this.localNombre !== '';
    },
    get localEtiqueta() {
      return `Local: ${this.localNombre}`;
    },
    get opcionesLocal() {
      return this.locales.map((l) => ({
        id: l.id,
        nombre: l.nombre,
        selected: String(l.id) === String(this.localSel),
      }));
    },

    // ── estado de la lista ──
    get hayError() {
      return this.error !== '';
    },
    get hayExito() {
      return this.exito !== '';
    },
    get verTabla() {
      return this.hayLocal && this.error === '';
    },
    get hayFiltros() {
      return this.desde !== '' || this.hasta !== '';
    },
    get vacio() {
      return !this.loading && this.error === '' && this.hayLocal && this.ventas.length === 0;
    },
    get vacioTexto() {
      return this.hayFiltros ? 'Sin ventas en el rango seleccionado.' : 'Sin ventas todavía.';
    },
    get resumen() {
      if (this.loading || !this.hayLocal || this.error !== '') return '';
      const n = this.ventas.length;
      return `${n} ${n === 1 ? 'venta' : 'ventas'}`;
    },
    get topeAlcanzado() {
      return this.ventas.length >= LIMITE;
    },
    get topeTexto() {
      return `Mostrando las últimas ${LIMITE} ventas. Acotá el rango de fechas para ver las demás.`;
    },

    get filas() {
      const puede = this.puedeAnular;
      return this.ventas.map((v) => {
        const abierta = this.abiertas[v.id] === true;
        const anulada = v.anulada === true;
        const items = (v.items || []).map((i) => ({
          clave: i.id,
          nombre: i.producto_nombre || `Producto #${i.producto_id}`,
          cantidad: cantidadVista(i.cantidad),
          precio: money(i.precio_unitario),
          subtotal: money(i.subtotal),
        }));
        let anulacion = '';
        if (anulada) {
          const cuando = fechaHora(v.anulada_en);
          anulacion = cuando ? `Anulada el ${cuando}` : 'Venta anulada';
          if (v.anulada_motivo) anulacion += ` · Motivo: ${v.anulada_motivo}`;
        }
        return {
          id: v.id,
          numero: `#${v.id}`,
          fecha: fechaHora(v.creado_en),
          vendedor: v.vendedor_nombre || '—',
          medio: v.medio_pago ? MEDIOS[v.medio_pago] || v.medio_pago : 'Sin especificar',
          total: money(v.total),
          cls: anulada ? 'fila-anulada' : '',
          anulada,
          abierta,
          chevron: abierta ? '▾' : '▸',
          labelToggle: `${abierta ? 'Ocultar' : 'Ver'} detalle de la venta ${v.id}`,
          puedeAnular: puede && !anulada,
          labelAnular: `Anular venta ${v.id}`,
          items,
          anulacion,
          hayNotas: Boolean(v.notas),
          notas: v.notas ? `Notas: ${v.notas}` : '',
        };
      });
    },

    // ── anular ──
    get anularAbierto() {
      return this.anulando !== null;
    },
    get anularTitulo() {
      return this.anulando ? `Anular venta #${this.anulando.id}` : '';
    },
    get anularBoton() {
      return this.guardando ? 'Anulando…' : 'Anular venta';
    },
    get hayErrorAnular() {
      return this.errorAnular !== '';
    },
    pedirAnular(ev) {
      this.anulando = { id: Number(ev.currentTarget.dataset.id) };
      this.motivo = '';
      this.errorAnular = '';
    },
    cerrarModal() {
      if (this.guardando) return;
      this.anulando = null;
    },
    async confirmarAnular() {
      if (this.guardando || this.anulando === null) return;
      this.guardando = true;
      this.errorAnular = '';
      const id = this.anulando.id;
      try {
        await anularVenta(this.localId, id, this.motivo.trim());
        this.anulando = null;
        this.exito = `Venta #${id} anulada.`;
        await this.recargar();
      } catch (e) {
        this.errorAnular = esErrorDeRed(e)
          ? 'No se pudo conectar. Revisá en la lista si la venta quedó anulada antes de reintentar.'
          : e.message || 'No se pudo anular la venta';
      } finally {
        this.guardando = false;
      }
    },
  }));
}
