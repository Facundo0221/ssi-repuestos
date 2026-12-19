import { Chart, BarController, BarElement, CategoryScale, LinearScale, Tooltip } from 'chart.js';
import { fetchPanel, fetchGenerales, fetchStockBajo, fetchLocales } from './api.js';
import { money, moneyEntero, qty, plural } from './format.js';

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);

// Build CSP de Alpine: el template solo referencia propiedades y getters de este componente.
export function registerDashboard(Alpine) {
  Alpine.data('dashboard', () => {
    // Fuera del estado reactivo: Alpine lo envolveria en un Proxy y Chart.js entraria en recursion.
    let grafico = null;
    let vivo = true;
    let alCambiarTema = null;

    return {
      panel: null, // respuesta de /ventas/panel
      generales: null, // respuesta de /ventas/estadisticas/generales
      bajos: [], // productos con stock bajo (para "A reponer")
      stockFallo: false,
      locales: [],
      selectedLocal: '', // '' = todos los locales
      loading: true,
      error: '',

      get modulos() {
        return this.$store.session.modules;
      },
      // El stock solo existe si el negocio maneja inventario (la polleria no lo pide ni lo muestra).
      get stockOn() {
        return this.modulos.inventario === true && this.modulos.catalogo === true;
      },
      get showStock() {
        return this.stockOn && this.generales !== null;
      },
      get showSelector() {
        return this.locales.length > 1;
      },
      get canSell() {
        return this.modulos.ventas === true;
      },
      get hasError() {
        return this.error !== '';
      },
      get rowCls() {
        return this.showStock ? '' : 'solo';
      },
      get nombre() {
        const u = this.$store.session.usuario;
        return u.nombre_real || u.username || '';
      },
      get saludo() {
        const h = new Date().getHours();
        const base = h < 12 ? 'Buen día' : h < 20 ? 'Buenas tardes' : 'Buenas noches';
        return this.nombre ? `${base}, ${this.nombre}` : base;
      },
      // El ultimo dia de la serie es "hoy" segun el backend (hora de Buenos Aires).
      get fechaTexto() {
        const serie = this.panel ? this.panel.serie_7_dias : [];
        if (serie.length === 0) return '';
        const [a, m, d] = serie[serie.length - 1].fecha.split('-').map(Number);
        const f = new Date(a, m - 1, d).toLocaleDateString('es-AR', { weekday: 'long', day: 'numeric', month: 'long' });
        return 'Hoy · ' + f;
      },
      get kpis() {
        const p = this.panel;
        const g = this.generales;
        const lista = [
          { key: 'hoy', label: 'Ventas de hoy', valor: p ? money(p.hoy.total) : '—', cls: '' },
          { key: 'tickets', label: 'Tickets', valor: p ? String(p.hoy.tickets) : '—', cls: '' },
          { key: 'promedio', label: 'Ticket promedio', valor: p && p.hoy.tickets > 0 ? money(p.hoy.promedio) : '—', cls: '' },
        ];
        if (this.showStock) {
          lista.push({ key: 'sin-stock', label: 'Sin stock', valor: plural(g.productos_sin_stock, 'producto', 'productos'), cls: 'kpi-danger' });
          lista.push({ key: 'stock-bajo', label: 'Stock bajo', valor: plural(g.productos_stock_bajo, 'producto', 'productos'), cls: 'kpi-warning' });
        }
        return lista;
      },
      get totalSemana() {
        if (!this.panel) return '';
        return money(this.panel.serie_7_dias.reduce((acum, d) => acum + Number(d.total), 0));
      },
      // Los mas urgentes primero: menor relacion stock / minimo.
      get reponer() {
        return this.bajos
          .map((p) => ({
            id: p.id,
            nombre: p.nombre,
            detalle: p.marca || p.codigo_barras || '',
            stock: `${qty(p.stock)} / mín. ${qty(p.stock_minimo)}`,
            ratio: Number(p.stock) / Number(p.stock_minimo || 1),
          }))
          .sort((a, b) => a.ratio - b.ratio || a.nombre.localeCompare(b.nombre, 'es'))
          .slice(0, 5);
      },
      get reponerVacio() {
        return this.bajos.length === 0;
      },
      get recientes() {
        if (!this.panel) return [];
        return this.panel.recientes.map((v) => ({
          key: v.id,
          numero: v.anulada ? `#${v.id} · anulada` : `#${v.id}`,
          hora: v.hora,
          local: v.local_nombre || '—',
          vendedor: v.vendedor_nombre || '—',
          total: money(v.total),
          cls: v.anulada ? 'anulada' : '',
        }));
      },
      get noRecientes() {
        return this.recientes.length === 0;
      },

      localId() {
        return this.selectedLocal === '' ? null : Number(this.selectedLocal);
      },

      async init() {
        alCambiarTema = () => this.drawChart();
        window.addEventListener('ssi:theme', alCambiarTema);
        await Promise.all([this.loadLocales(), this.loadAll()]);
      },
      destroy() {
        vivo = false;
        if (alCambiarTema) window.removeEventListener('ssi:theme', alCambiarTema);
        if (grafico) {
          grafico.destroy();
          grafico = null;
        }
      },

      async loadAll() {
        await Promise.all([this.reloadPanel(), this.loadStock()]);
      },
      async reloadPanel() {
        this.loading = true;
        this.error = '';
        try {
          this.panel = await fetchPanel(this.localId());
        } catch (e) {
          this.error = e.message || 'No se pudo cargar el panel';
        } finally {
          this.loading = false;
        }
        this.$nextTick(() => this.drawChart());
      },
      // Nunca lanza: si el stock falla, el resto del Dashboard sigue funcionando.
      async loadStock() {
        if (!this.stockOn) return;
        try {
          const [g, b] = await Promise.all([fetchGenerales(), fetchStockBajo()]);
          this.generales = g;
          this.bajos = Array.isArray(b) ? b : [];
          this.stockFallo = false;
        } catch {
          this.generales = null;
          this.bajos = [];
          this.stockFallo = true;
        }
      },
      async loadLocales() {
        if (this.modulos.locales !== true) return;
        try {
          const r = await fetchLocales();
          this.locales = Array.isArray(r) ? r : [];
        } catch {
          this.locales = [];
        }
      },
      // El selector filtra las ventas; el stock es global (deuda anotada para S5).
      async localChanged() {
        await this.reloadPanel();
      },

      drawChart() {
        const canvas = this.$refs.grafico;
        if (!canvas || !vivo) return;
        if (grafico) {
          grafico.destroy();
          grafico = null;
        }
        const serie = this.panel ? this.panel.serie_7_dias : [];
        if (serie.length === 0) return;

        const css = getComputedStyle(document.documentElement);
        const color = (nombre) => css.getPropertyValue(nombre).trim();
        const ultimo = serie.length - 1;
        grafico = new Chart(canvas, {
          type: 'bar',
          data: {
            labels: serie.map((d) => {
              const [, mes, dia] = d.fecha.split('-');
              return `${dia}/${mes}`;
            }),
            datasets: [
              {
                data: serie.map((d) => Number(d.total)),
                backgroundColor: serie.map((_, i) => (i === ultimo ? color('--color-accent') : color('--color-muted'))),
                borderRadius: 4,
                borderSkipped: false,
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
              legend: { display: false },
              tooltip: { callbacks: { label: (ctx) => money(ctx.raw) } },
            },
            scales: {
              y: {
                beginAtZero: true,
                ticks: { color: color('--color-muted'), callback: (v) => moneyEntero(v) },
                grid: { color: color('--color-border') },
              },
              x: { ticks: { color: color('--color-muted') }, grid: { display: false } },
            },
          },
        });
      },
    };
  });
}
