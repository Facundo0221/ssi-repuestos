import { fetchCierreCaja, fetchLocales } from './api.js';
import { money } from './format.js';

const ZONA = 'America/Argentina/Buenos_Aires';
const MEDIOS = {
  efectivo: 'Efectivo',
  transferencia: 'Transferencia',
  debito: 'Débito',
  credito: 'Crédito',
  qr: 'QR',
  sin_especificar: 'Sin especificar',
};

// YYYY-MM-DD de hoy en Buenos Aires (el dia que usa el backend para agrupar).
function hoyBA() {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: ZONA,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(new Date());
}

// Dinero en centavos enteros: nada de floats al calcular el promedio ni al ordenar.
function aCentavos(texto) {
  const [ent, dec = ''] = String(texto).split('.');
  return Number(ent) * 100 + Number((dec + '00').slice(0, 2));
}
function centavosATexto(c) {
  return `${Math.floor(c / 100)}.${String(c % 100).padStart(2, '0')}`;
}

function fechaLarga(iso) {
  const [y, m, d] = String(iso).split('-').map(Number);
  if (!y || !m || !d) return '';
  return new Date(y, m - 1, d).toLocaleDateString('es-AR', {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  });
}

// Cierre de caja (B6b): solo consulta. Los handlers no reciben argumentos (build CSP de Alpine).
export function registerCierre(Alpine) {
  Alpine.data('cierre', () => ({
    locales: [],
    localesListos: false,
    localSel: '',
    fecha: hoyBA(),
    data: null,
    loading: true,
    error: '',
    pedido: 0, // descarta respuestas viejas si el usuario cambia fecha o local rapido

    init() {
      this.arrancar();
    },

    async arrancar() {
      this.error = '';
      try {
        const r = await fetchLocales();
        this.locales = Array.isArray(r) ? r : [];
      } catch (e) {
        this.error = e.message || 'No se pudieron cargar los locales';
        this.loading = false;
        return;
      }
      this.localesListos = true;
      if (this.locales.length === 0) {
        this.loading = false;
        return;
      }
      if (this.localSel === '') {
        const propio = this.$store.session.usuario.local_id;
        const hay = this.locales.some((l) => l.id === propio);
        this.localSel = String(hay ? propio : this.locales[0].id);
      }
      await this.recargar();
    },
    async recargar() {
      if (this.localId === null || this.fecha === '') {
        this.data = null;
        this.loading = false;
        return;
      }
      const n = ++this.pedido;
      this.loading = true;
      this.error = '';
      this.data = null; // nunca mostrar cifras de otra fecha o local mientras carga
      try {
        const r = await fetchCierreCaja(this.localId, this.fecha);
        if (n !== this.pedido) return;
        this.data = r;
      } catch (e) {
        if (n !== this.pedido) return;
        this.error = e.message || 'No se pudo cargar el cierre de caja';
      } finally {
        if (n === this.pedido) this.loading = false;
      }
    },
    reintentar() {
      if (this.localesListos) this.recargar();
      else this.arrancar();
    },
    actualizar() {
      this.recargar();
    },
    filtrar() {
      this.recargar();
    },
    cambioLocal(ev) {
      this.localSel = ev.target.value;
      this.recargar();
    },

    // ── contexto ──
    get mediosOn() {
      return this.$store.session.modules.medios_pago === true;
    },
    get localId() {
      return this.localSel === '' ? null : Number(this.localSel);
    },
    get sinLocales() {
      return this.localesListos && this.locales.length === 0;
    },
    get hayLocal() {
      return this.localId !== null;
    },
    get selectorLocal() {
      return this.locales.length > 1;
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

    // ── estado ──
    get hayError() {
      return this.error !== '';
    },
    get sinFecha() {
      return this.hayLocal && this.fecha === '';
    },
    get hayDatos() {
      return this.data !== null && this.error === '';
    },
    get fechaLarga() {
      return this.data ? fechaLarga(this.data.fecha) : '';
    },
    get sinVentas() {
      return this.hayDatos && this.data.total_ventas === 0;
    },
    get verTablas() {
      return this.hayDatos && this.data.total_ventas > 0;
    },

    // ── tarjetas ──
    get totalVendido() {
      return this.data ? money(this.data.monto_total) : '';
    },
    get cantidadVentas() {
      return this.data ? String(this.data.total_ventas) : '';
    },
    get ticketPromedio() {
      if (!this.data || this.data.total_ventas === 0) return '—';
      const prom = Math.round(aCentavos(this.data.monto_total) / this.data.total_ventas);
      return money(centavosATexto(prom));
    },
    get cantidadAnuladas() {
      return this.data ? String(this.data.ventas_anuladas) : '';
    },

    // ── tablas ──
    get filasVendedor() {
      if (!this.data) return [];
      return (this.data.por_vendedor || [])
        .map((v, i) => ({
          clave: i,
          nombre: v.nombre_real || v.username || 'Sin usuario',
          tickets: String(v.cantidad_ventas),
          centavos: aCentavos(v.monto_total),
          total: money(v.monto_total),
        }))
        .sort((a, b) => b.centavos - a.centavos || a.nombre.localeCompare(b.nombre, 'es'));
    },
    get filasMedio() {
      if (!this.data) return [];
      return (this.data.por_medio_pago || []).map((m) => ({
        clave: m.medio_pago,
        nombre: MEDIOS[m.medio_pago] || m.medio_pago,
        tickets: String(m.cantidad_ventas),
        total: money(m.monto_total),
      }));
    },
  }));
}
