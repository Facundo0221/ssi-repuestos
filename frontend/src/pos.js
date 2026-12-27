import {
  fetchProductosVenta,
  fetchCategorias,
  fetchSubcategorias,
  fetchLocales,
  crearVenta,
} from './api.js';
import { money } from './format.js';

const MEDIOS = [
  { valor: 'efectivo', label: 'Efectivo' },
  { valor: 'transferencia', label: 'Transferencia' },
  { valor: 'debito', label: 'Débito' },
  { valor: 'credito', label: 'Crédito' },
  { valor: 'qr', label: 'QR' },
];
const LIMITE_TARJETAS = 120; // tope de tarjetas dibujadas (catalogos grandes en el celular)
const MAX_TOTAL_CENTAVOS = 9999999999; // Numeric(10,2) de ventas.total
const ZONA = 'America/Argentina/Buenos_Aires';

const normaliza = (t) =>
  String(t ?? '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');

// Dinero en centavos y cantidades en milesimas, siempre enteros: el total que se ve en pantalla
// es el que calcula el servidor (subtotal por linea con redondeo mitad-arriba, total = suma).
function aCentavos(texto) {
  const [ent, dec = ''] = String(texto).split('.');
  return Number(ent) * 100 + Number((dec + '00').slice(0, 2));
}
function centavosATexto(c) {
  return `${Math.floor(c / 100)}.${String(c % 100).padStart(2, '0')}`;
}
const dinero = (c) => money(centavosATexto(c));

// "1,350" o "1.35" -> 1350. NaN si no es un numero positivo con hasta 3 decimales.
function aMilesimas(texto) {
  const t = String(texto ?? '').trim().replace(',', '.');
  if (!/^\d{1,7}(\.\d{1,3})?$/.test(t)) return NaN;
  const [ent, dec = ''] = t.split('.');
  return Number(ent) * 1000 + Number((dec + '000').slice(0, 3));
}
function subtotalCentavos(milesimas, centavos) {
  return Number((BigInt(milesimas) * BigInt(centavos) + 500n) / 1000n);
}
// Formato que espera la API: "1.350"
function cantidadApi(m) {
  return `${Math.floor(m / 1000)}.${String(m % 1000).padStart(3, '0')}`;
}
function cantidadVista(m, unidad) {
  const n = m / 1000;
  if (unidad === 'unidad') return n.toLocaleString('es-AR');
  return n.toLocaleString('es-AR', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
}
const sufijoUnidad = (u) => (u === 'unidad' ? '' : u);
const etiquetaPrecio = (u) => (u === 'unidad' ? 'c/u' : `/${u}`);

// El servidor cobra precio_oferta siempre que sea mayor que 0 (aunque sea mas alto que el base).
function precioEfectivo(p) {
  return Number(p.precio_oferta) > 0 ? p.precio_oferta : p.precio;
}

// Error sin respuesta HTTP (red caida, timeout): la venta pudo haberse registrado.
function esErrorDeRed(e) {
  if (e instanceof TypeError) return true;
  return /failed to fetch|networkerror|load failed|network request failed/i.test(String((e && e.message) || ''));
}

function horaVista(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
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

// Punto de venta (B4.1). Los botones llevan data-id / data-medio y los handlers los leen del
// evento (el build CSP de Alpine no admite argumentos en los templates).
export function registerPos(Alpine) {
  Alpine.data('pos', () => ({
    productos: [],
    subMap: {}, // id de subcategoria -> { nombre }
    locales: [],
    loading: true,
    error: '',

    q: '',
    filtroSub: '',
    filtroCil: '', // '' | '110' | '150' | '200' (solo con el modulo compatibilidades)
    seqProductos: 0, // descarta respuestas viejas al recargar el catalogo
    localSel: '',

    lineas: [], // { id, nombre, unidad, precioC, cantidadTxt }
    ticketAbierto: false,
    medio: 'efectivo',
    fase: 'editando', // 'editando' | 'cobrando' | 'confirmada'
    errorCobro: '',
    avisoRed: false,
    recibo: null,

    init() {
      this.cargar();
    },

    async cargar() {
      this.loading = true;
      this.error = '';
      try {
        if (this.sinLocal) return;
        await this.cargarLocales(); // antes del catalogo: el stock depende del local elegido
        const [productos, cats] = await Promise.all([
          fetchProductosVenta(this.catalogoLocalId),
          fetchCategorias(),
        ]);
        const subs = await Promise.all(cats.map((c) => fetchSubcategorias(c.id)));
        const mapa = {};
        subs.forEach((lista) => {
          lista.forEach((s) => {
            mapa[s.id] = { nombre: s.nombre };
          });
        });
        this.subMap = mapa;
        this.productos = productos;
      } catch (e) {
        this.error = e.message || 'No se pudo cargar el punto de venta';
      } finally {
        this.loading = false;
      }
    },
    async cargarLocales() {
      try {
        const r = await fetchLocales();
        this.locales = Array.isArray(r) ? r : [];
      } catch (e) {
        if (!this.esVendedor) throw e; // el vendedor solo necesita su local_id
        this.locales = [];
      }
      if (!this.esVendedor && this.locales.length > 0 && this.localSel === '') {
        this.localSel = String(this.locales[0].id);
      }
    },

    // ── contexto: modulos, rol y local ──
    get mediosOn() {
      return this.$store.session.modules.medios_pago === true;
    },
    get inventarioOn() {
      return this.$store.session.modules.inventario === true;
    },
    get compatOn() {
      return this.$store.session.modules.compatibilidades === true;
    },
    // Sin inventario NO se pide local_id: el servidor inyectaria stock 0 en todos los productos.
    get catalogoLocalId() {
      return this.inventarioOn ? this.localId : null;
    },
    get esVendedor() {
      return this.$store.session.usuario.rol === 'vendedor';
    },
    get escritorio() {
      return window.matchMedia('(min-width: 900px)').matches;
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
      return !this.esVendedor && !this.loading && this.error === '' && this.locales.length === 0;
    },
    get posListo() {
      return !this.loading && this.error === '' && !this.sinLocal && !this.sinLocales;
    },
    get hayError() {
      return this.error !== '';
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
    get opcionesLocal() {
      return this.locales.map((l) => ({
        id: l.id,
        nombre: l.nombre,
        selected: String(l.id) === String(this.localSel),
      }));
    },
    cambioLocal(ev) {
      this.localSel = ev.currentTarget.value;
      if (this.inventarioOn) this.recargarProductos();
    },
    // Recarga solo el catalogo (sin tocar `loading`, que ocultaria el POS y el recibo).
    // Si falla se conserva el catalogo anterior.
    async recargarProductos() {
      const n = this.seqProductos + 1;
      this.seqProductos = n;
      try {
        const lista = await fetchProductosVenta(this.catalogoLocalId);
        if (n === this.seqProductos) this.productos = lista;
      } catch {
        /* sin cambios */
      }
    },

    // ── catalogo ──
    get chips() {
      const usadas = new Set(this.productos.map((p) => p.subcategoria_id));
      const subs = Object.entries(this.subMap)
        .filter(([id]) => usadas.has(Number(id)))
        .map(([id, s]) => ({ id: String(id), nombre: s.nombre }))
        .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es-AR'));
      return [{ id: 'todas', nombre: 'Todas' }, ...subs].map((c) => {
        const activo = c.id === 'todas' ? this.filtroSub === '' : c.id === this.filtroSub;
        return { ...c, cls: activo ? 'activo' : '', pressed: activo ? 'true' : 'false' };
      });
    },
    get hayChips() {
      return this.chips.length > 1;
    },
    elegirSub(ev) {
      const id = ev.currentTarget.dataset.id;
      this.filtroSub = id === 'todas' ? '' : id;
    },
    get chipsCil() {
      return [
        { id: 'todas', nombre: 'Todas' },
        { id: '110', nombre: '110 cc' },
        { id: '150', nombre: '150 cc' },
        { id: '200', nombre: '200 cc' },
      ].map((c) => {
        const activo = c.id === 'todas' ? this.filtroCil === '' : c.id === this.filtroCil;
        return { ...c, cls: activo ? 'activo' : '', pressed: activo ? 'true' : 'false' };
      });
    },
    elegirCil(ev) {
      const id = ev.currentTarget.dataset.cil;
      this.filtroCil = id === 'todas' ? '' : id;
    },

    // ── stock por local (solo con el modulo inventario) ──
    // stock_local llega como string ("12.000"): siempre por Number(). null = sin control de stock.
    stockDe(p) {
      if (!this.inventarioOn) return null;
      if (p.stock_local === null || p.stock_local === undefined) return null;
      const n = Number(p.stock_local);
      return Number.isFinite(n) ? n : null;
    },
    sinStock(p) {
      const s = this.stockDe(p);
      return s !== null && s <= 0;
    },
    hayStock(p) {
      return this.stockDe(p) !== null;
    },
    stockTexto(p) {
      const s = this.stockDe(p);
      if (s === null) return '';
      const suf = sufijoUnidad(p.unidad);
      return `Stock: ${cantidadVista(Math.round(Math.max(s, 0) * 1000), p.unidad)}${suf ? ' ' + suf : ''}`;
    },
    // Milesimas disponibles de un producto del carrito; null si no hay control de stock.
    disponibleMilesimas(id) {
      const p = this.productos.find((x) => x.id === id);
      if (!p) return null;
      const s = this.stockDe(p);
      return s === null ? null : Math.round(Math.max(s, 0) * 1000);
    },
    mensajeStock(disp, unidad) {
      if (disp <= 0) return 'Sin stock en este local.';
      const suf = sufijoUnidad(unidad);
      const plural = disp === 1000 ? '' : 's';
      return `Solo ${cantidadVista(disp, unidad)}${suf ? ' ' + suf : ''} disponible${plural}.`;
    },
    get localSinStock() {
      return (
        this.inventarioOn &&
        this.posListo &&
        this.productos.length > 0 &&
        this.productos.every((p) => this.sinStock(p))
      );
    },
    get filtradas() {
      const q = normaliza(this.q.trim());
      const sub = this.filtroSub === '' ? null : Number(this.filtroSub);
      return this.productos
        .filter((p) => {
          if (sub !== null && p.subcategoria_id !== sub) return false;
          if (this.compatOn && this.filtroCil !== '' && p[`moto_${this.filtroCil}`] !== true) return false;
          if (q === '') return true;
          return normaliza([p.nombre, p.marca, p.codigo_barras].join(' ')).includes(q);
        })
        .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es-AR'));
    },
    get tarjetas() {
      const enCarrito = new Set(this.lineas.map((l) => l.id));
      return this.filtradas.slice(0, LIMITE_TARJETAS).map((p) => {
        const efectivoC = aCentavos(precioEfectivo(p));
        const baseC = aCentavos(p.precio);
        const detalle = [p.marca, p.medida].filter(Boolean).join(' · ');
        return {
          id: p.id,
          nombre: p.nombre,
          detalle,
          hayDetalle: detalle !== '',
          precio: dinero(efectivoC),
          precioBase: dinero(baseC),
          hayOferta: efectivoC < baseC,
          unidad: etiquetaPrecio(p.unidad),
          cls: enCarrito.has(p.id) ? 'en-carrito' : '',
          sinStock: this.sinStock(p),
          hayStock: this.hayStock(p),
          stockTexto: this.stockTexto(p),
        };
      });
    },
    get hayMas() {
      return this.filtradas.length > LIMITE_TARJETAS;
    },
    get masTexto() {
      return `Mostrando ${LIMITE_TARJETAS} de ${this.filtradas.length}. Afiná la búsqueda para ver el resto.`;
    },
    get sinResultados() {
      return this.posListo && this.filtradas.length === 0;
    },

    // ── carrito ──
    nuevaLinea(p, cantidadTxt) {
      return {
        id: p.id,
        nombre: p.nombre,
        unidad: p.unidad,
        precioC: aCentavos(precioEfectivo(p)),
        cantidadTxt,
      };
    },
    tocarProducto(ev) {
      if (this.fase === 'cobrando') return;
      if (this.fase === 'confirmada') this.nuevaVenta();
      const id = Number(ev.currentTarget.dataset.id);
      const p = this.productos.find((x) => x.id === id);
      if (!p) return;
      this.errorCobro = '';
      this.avisoRed = false;
      const existente = this.lineas.find((l) => l.id === id);
      if (p.unidad === 'unidad') {
        if (existente) {
          const m = aMilesimas(existente.cantidadTxt);
          existente.cantidadTxt = String((Number.isFinite(m) ? Math.floor(m / 1000) : 0) + 1);
        } else {
          this.lineas.push(this.nuevaLinea(p, '1'));
        }
        return;
      }
      // Por kg / litro / otra unidad: se abre el ticket con la cantidad lista para tipear el peso.
      if (!existente) this.lineas.push(this.nuevaLinea(p, ''));
      this.ticketAbierto = true;
      this.$nextTick(() => this.enfocarCantidad(id));
    },
    enfocarCantidad(id) {
      const el = this.$root.querySelector(`.pos-cantidad-input[data-id="${id}"]`);
      if (el) {
        el.focus();
        el.select();
      }
    },
    lineaDe(ev) {
      return this.lineas.find((l) => l.id === Number(ev.currentTarget.dataset.id));
    },
    cambioCantidad(ev) {
      const l = this.lineaDe(ev);
      if (!l) return;
      l.cantidadTxt = ev.currentTarget.value;
      this.errorCobro = '';
      this.avisoRed = false;
    },
    ajustar(ev, delta) {
      const l = this.lineaDe(ev);
      if (!l) return;
      const m = aMilesimas(l.cantidadTxt);
      const base = Number.isFinite(m) ? Math.floor(m / 1000) : 0;
      l.cantidadTxt = String(Math.max(1, base + delta));
    },
    sumar(ev) {
      this.ajustar(ev, 1);
    },
    restar(ev) {
      this.ajustar(ev, -1);
    },
    quitar(ev) {
      const id = Number(ev.currentTarget.dataset.id);
      this.lineas = this.lineas.filter((l) => l.id !== id);
      this.errorCobro = '';
      this.avisoRed = false;
    },
    vaciar() {
      this.lineas = [];
      this.errorCobro = '';
      this.avisoRed = false;
    },

    // ── ticket ──
    get filasTicket() {
      return this.lineas.map((l) => {
        const m = aMilesimas(l.cantidadTxt);
        const esUnidad = l.unidad === 'unidad';
        const disp = this.disponibleMilesimas(l.id);
        const excede = disp !== null && Number.isFinite(m) && m > disp;
        const ok = Number.isFinite(m) && m > 0 && (!esUnidad || m % 1000 === 0) && !excede;
        const sub = ok ? subtotalCentavos(m, l.precioC) : 0;
        return {
          id: l.id,
          nombre: l.nombre,
          cantidad: l.cantidadTxt,
          ok,
          subC: sub,
          cls: ok ? '' : 'invalida',
          precio: `${dinero(l.precioC)} ${etiquetaPrecio(l.unidad)}`,
          subtotal: ok ? dinero(sub) : '—',
          esUnidad,
          sufijo: sufijoUnidad(l.unidad),
          hayUnidad: !esUnidad,
          hayMensaje: !ok && l.cantidadTxt.trim() !== '',
          mensaje: excede
            ? this.mensajeStock(disp, l.unidad)
            : esUnidad
              ? 'Ingresá un número entero mayor a 0.'
              : 'Ingresá una cantidad mayor a 0, hasta 3 decimales.',
          labelCantidad: `Cantidad de ${l.nombre}`,
          labelQuitar: `Quitar ${l.nombre}`,
          labelMenos: `Menos ${l.nombre}`,
          labelMas: `Más ${l.nombre}`,
        };
      });
    },
    get totalC() {
      return this.filasTicket.reduce((acc, f) => acc + f.subC, 0);
    },
    get total() {
      return dinero(this.totalC);
    },
    get totalExcedido() {
      return this.totalC > MAX_TOTAL_CENTAVOS;
    },
    get carritoVacio() {
      return this.lineas.length === 0;
    },
    get puedeVaciar() {
      return this.lineas.length > 0 && this.fase === 'editando';
    },
    get enEdicion() {
      return this.fase !== 'confirmada';
    },
    get confirmada() {
      return this.fase === 'confirmada';
    },
    get ticketCls() {
      return this.ticketAbierto ? 'abierto' : '';
    },
    get barraVisible() {
      return this.lineas.length > 0 && !this.ticketAbierto && this.fase !== 'confirmada';
    },
    get resumenBarra() {
      const n = this.lineas.length;
      return `${n} ${n === 1 ? 'ítem' : 'ítems'} · ${this.total}`;
    },
    abrirTicket() {
      this.ticketAbierto = true;
    },
    cerrarTicket() {
      if (this.fase === 'confirmada') this.nuevaVenta();
      else this.ticketAbierto = false;
    },
    teclaEscape() {
      if (this.ticketAbierto && !this.escritorio) this.cerrarTicket();
    },

    // ── medio de pago ──
    get medios() {
      return MEDIOS.map((m) => ({
        valor: m.valor,
        label: m.label,
        cls: m.valor === this.medio ? 'activo' : '',
        pressed: m.valor === this.medio ? 'true' : 'false',
      }));
    },
    elegirMedio(ev) {
      this.medio = ev.currentTarget.dataset.medio;
    },

    // ── cobrar ──
    get lineasOk() {
      return this.lineas.length > 0 && this.filasTicket.every((f) => f.ok);
    },
    get puedeCobrar() {
      return (
        this.fase === 'editando' &&
        this.lineasOk &&
        !this.totalExcedido &&
        this.localId !== null &&
        !this.sinLocal
      );
    },
    get noPuedeCobrar() {
      return !this.puedeCobrar;
    },
    get botonCobrar() {
      return this.fase === 'cobrando' ? 'Cobrando…' : `Cobrar ${this.total}`;
    },
    get hayErrorCobro() {
      return this.errorCobro !== '';
    },
    async cobrar() {
      if (!this.puedeCobrar) return;
      this.fase = 'cobrando';
      this.errorCobro = '';
      this.avisoRed = false;
      const snapshot = this.lineas.map((l) => ({ id: l.id, nombre: l.nombre, unidad: l.unidad }));
      const cuerpo = {
        items: this.lineas.map((l) => ({
          producto_id: l.id,
          cantidad: cantidadApi(aMilesimas(l.cantidadTxt)),
        })),
      };
      if (this.mediosOn) cuerpo.medio_pago = this.medio;
      try {
        const venta = await crearVenta(this.localId, cuerpo);
        this.recibo = this.armarRecibo(venta, snapshot);
        this.lineas = [];
        this.medio = 'efectivo';
        this.fase = 'confirmada';
        this.ticketAbierto = true;
        if (this.inventarioOn) this.recargarProductos();
      } catch (e) {
        this.fase = 'editando';
        if (esErrorDeRed(e)) {
          this.avisoRed = true;
        } else {
          this.errorCobro = e.message || 'No se pudo registrar la venta';
          // El stock pudo cambiar (otra caja, otro usuario): se refresca y el carrito queda como esta.
          if (this.inventarioOn) this.recargarProductos();
        }
      }
    },
    armarRecibo(venta, snapshot) {
      const porId = Object.fromEntries(snapshot.map((s) => [s.id, s]));
      const items = (venta.items || []).map((i) => {
        const s = porId[i.producto_id] || { nombre: `Producto ${i.producto_id}`, unidad: 'unidad' };
        const m = aMilesimas(String(i.cantidad));
        const cant = Number.isFinite(m) ? cantidadVista(m, s.unidad) : String(i.cantidad);
        const suf = sufijoUnidad(s.unidad);
        return {
          clave: i.producto_id,
          nombre: s.nombre,
          detalle: `${cant}${suf ? ' ' + suf : ''} × ${money(i.precio_unitario)}`,
          subtotal: money(i.subtotal),
        };
      });
      const u = this.$store.session.usuario;
      const medioDef = MEDIOS.find((m) => m.valor === venta.medio_pago);
      const lugar = [this.localNombre, u.nombre_real || u.username].filter(Boolean).join(' · ');
      return {
        numero: `Venta #${venta.id}`,
        hora: horaVista(venta.creado_en),
        lugar,
        items,
        total: money(venta.total),
        hayMedio: Boolean(medioDef),
        medio: medioDef ? medioDef.label : '',
      };
    },
    nuevaVenta() {
      this.fase = 'editando';
      this.recibo = null;
      this.lineas = [];
      this.errorCobro = '';
      this.avisoRed = false;
      this.ticketAbierto = false;
    },
  }));
}
