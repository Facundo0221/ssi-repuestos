import {
  fetchProductos,
  crearProducto,
  editarProducto,
  fetchCategorias,
  fetchSubcategorias,
  fetchLocales,
  ajustarStock,
} from './api.js';
import { money, qty, plural } from './format.js';

const UNIDADES = ['unidad', 'kg', 'litro'];
const LIMITE_FILAS = 300; // tope de filas dibujadas: mas alla se pide afinar la busqueda
const MAX_DINERO = 99999999.99; // Numeric(10,2)
const MAX_CANTIDAD = 9999999.999; // Numeric(10,3)

const normaliza = (t) =>
  String(t ?? '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');

// Acepta coma o punto decimal. Vacio -> NaN.
function decimal(v) {
  const t = String(v ?? '').trim();
  if (t === '') return NaN;
  return Number(t.replace(',', '.'));
}
const dineroValido = (v) => {
  const n = decimal(v);
  return Number.isFinite(n) && n >= 0 && n <= MAX_DINERO;
};
const aDinero = (v) => decimal(v).toFixed(2);
const dineroONull = (v) => (String(v ?? '').trim() === '' ? null : aDinero(v));
const textoONull = (v) => {
  const t = String(v ?? '').trim();
  return t === '' ? null : t;
};

// Pantalla Productos (B3.2). Los botones de fila llevan data-id / data-activar y los handlers
// los leen del evento (el build CSP de Alpine no admite argumentos en los templates).
// El stock actual NO se edita aca: es la suma de los stocks por local y se ajusta aparte (B3.3).
export function registerProductos(Alpine) {
  Alpine.data('productos', () => ({
    productos: [],
    subMap: {}, // id de subcategoria -> { nombre, categoria }
    loading: true,
    error: '',

    // filtros (todos en el cliente)
    q: '',
    filtroSub: '',
    soloOferta: false,
    soloStock: false,
    stockBajo: false,
    verInactivos: false,

    // modal crear / editar
    modal: null, // { modo: 'crear' | 'editar', id }
    original: null, // forma normalizada del producto que se esta editando
    nombre: '',
    descripcion: '',
    precio: '',
    unidadSel: 'unidad',
    unidadOtro: '',
    subId: '',
    marca: '',
    medida: '',
    codigoBarras: '',
    precioCosto: '',
    precioOferta: '',
    imagenUrl: '',
    stockMinimo: '',
    moto110: false,
    moto150: false,
    moto200: false,
    guardando: false,
    errorModal: '',

    // desactivar / reactivar
    confirmar: null, // { id, nombre, activar }
    errorConfirmar: '',

    // ajustar stock (B3.3)
    ajuste: null, // { id, nombre, unidad }
    locales: [],
    ajLocal: '',
    ajTipo: 'entrada', // 'entrada' | 'salida'
    ajCantidad: '',
    ajMotivo: '',
    ajGuardando: false,
    ajError: '',
    ajResultado: null, // { antes, despues } una vez registrado

    init() {
      this.cargar(false);
    },

    async cargar(silencioso) {
      if (!silencioso) this.loading = true;
      this.error = '';
      try {
        const [productos, cats] = await Promise.all([fetchProductos(), fetchCategorias()]);
        const subs = await Promise.all(cats.map((c) => fetchSubcategorias(c.id)));
        const mapa = {};
        cats.forEach((c, i) => {
          subs[i].forEach((s) => {
            mapa[s.id] = { nombre: s.nombre, categoria: c.nombre };
          });
        });
        this.subMap = mapa;
        this.productos = productos;
      } catch (e) {
        this.error = e.message || 'No se pudieron cargar los productos';
      } finally {
        this.loading = false;
      }
    },

    // ── gating por modulo ──
    get inventarioOn() {
      return this.$store.session.modules.inventario === true;
    },
    get compatOn() {
      return this.$store.session.modules.compatibilidades === true;
    },
    // Ajustar stock: modulo inventario + gerente/root (el backend exige require_gerente).
    get puedeAjustarStock() {
      const rol = this.$store.session.usuario.rol;
      return this.inventarioOn && (rol === 'root' || rol === 'gerente');
    },

    // ── listado ──
    get opcionesSub() {
      return Object.entries(this.subMap)
        .map(([id, s]) => ({ id: Number(id), label: `${s.categoria} › ${s.nombre}` }))
        .sort((a, b) => a.label.localeCompare(b.label, 'es-AR'));
    },
    get opcionesModal() {
      return this.opcionesSub.map((o) => ({ ...o, selected: String(o.id) === String(this.subId) }));
    },
    get sinSub() {
      return this.subId === '';
    },
    get sinOpcionesSub() {
      return this.opcionesSub.length === 0;
    },
    esStockBajo(p) {
      return Number(p.stock_minimo) > 0 && Number(p.stock) <= Number(p.stock_minimo);
    },
    get filtradas() {
      const q = normaliza(this.q.trim());
      const sub = this.filtroSub === '' ? null : Number(this.filtroSub);
      return this.productos
        .filter((p) => {
          if (!p.activo && !this.verInactivos) return false;
          if (sub !== null && p.subcategoria_id !== sub) return false;
          if (this.soloOferta && (p.precio_oferta === null || p.precio_oferta === undefined)) return false;
          if (this.soloStock && !(Number(p.stock) > 0)) return false;
          if (this.stockBajo && !this.esStockBajo(p)) return false;
          if (q === '') return true;
          return normaliza([p.nombre, p.marca, p.codigo_barras, p.descripcion].join(' ')).includes(q);
        })
        .sort((a, b) => a.nombre.localeCompare(b.nombre, 'es-AR'));
    },
    vista(p) {
      const s = this.subMap[p.subcategoria_id];
      const hayOferta = p.precio_oferta !== null && p.precio_oferta !== undefined;
      return {
        id: p.id,
        nombre: p.nombre,
        codigo: p.codigo_barras || '',
        hayCodigo: Boolean(p.codigo_barras),
        clasificacion: s ? `${s.categoria} › ${s.nombre}` : '—',
        marca: p.marca || '',
        precio: money(p.precio),
        hayOferta,
        oferta: hayOferta ? money(p.precio_oferta) : '',
        unidad: p.unidad,
        stock: qty(p.stock),
        stockCls: this.esStockBajo(p) ? 'stock-pill' : '',
        activo: p.activo,
        inactivo: !p.activo,
        cls: p.activo ? '' : 'fila-inactiva',
        puedeAjustar: this.puedeAjustarStock && p.activo === true,
      };
    },
    get filas() {
      return this.filtradas.slice(0, LIMITE_FILAS).map((p) => this.vista(p));
    },
    get hayMas() {
      return this.filtradas.length > LIMITE_FILAS;
    },
    get masTexto() {
      return `Mostrando ${LIMITE_FILAS} de ${this.filtradas.length}. Afiná la búsqueda para ver el resto.`;
    },
    get hayError() {
      return this.error !== '';
    },
    get vacio() {
      return !this.loading && this.error === '' && this.filtradas.length === 0;
    },
    get resumen() {
      return plural(this.filtradas.length, 'producto', 'productos');
    },

    // ── formulario ──
    get modalAbierto() {
      return this.modal !== null;
    },
    get modalTitulo() {
      return this.modal && this.modal.modo === 'editar' ? 'Editar producto' : 'Nuevo producto';
    },
    get modalBoton() {
      return this.guardando ? 'Guardando…' : 'Guardar';
    },
    get unidadEsOtro() {
      return this.unidadSel === 'otro';
    },
    get unidadFinal() {
      return this.unidadSel === 'otro' ? this.unidadOtro.trim() : this.unidadSel;
    },
    get precioOk() {
      return dineroValido(this.precio);
    },
    get costoOk() {
      return this.precioCosto.trim() === '' || dineroValido(this.precioCosto);
    },
    get ofertaOk() {
      return this.precioOferta.trim() === '' || dineroValido(this.precioOferta);
    },
    get minimoOk() {
      const t = this.stockMinimo.trim();
      if (t === '') return true;
      const n = decimal(t);
      return Number.isFinite(n) && n >= 0 && n <= MAX_CANTIDAD;
    },
    get unidadOk() {
      const u = this.unidadFinal;
      return u !== '' && u.length <= 20;
    },
    get puedeGuardar() {
      return (
        this.nombre.trim() !== '' &&
        this.precioOk &&
        this.costoOk &&
        this.ofertaOk &&
        this.minimoOk &&
        this.unidadOk &&
        !this.guardando
      );
    },
    get noPuedeGuardar() {
      return !this.puedeGuardar;
    },
    get mensajeValidacion() {
      if (this.precio.trim() !== '' && !this.precioOk) return 'El precio tiene que ser un número mayor o igual a 0.';
      if (!this.costoOk) return 'El precio de costo no es válido.';
      if (!this.ofertaOk) return 'El precio de oferta no es válido.';
      if (!this.minimoOk) return 'El stock mínimo no es válido.';
      return '';
    },
    get hayValidacion() {
      return this.mensajeValidacion !== '';
    },
    get hayErrorModal() {
      return this.errorModal !== '';
    },

    // Forma normalizada de lo que hay en el formulario (misma forma que desdeProducto).
    valores() {
      const v = {
        nombre: this.nombre.trim(),
        descripcion: textoONull(this.descripcion),
        precio: aDinero(this.precio),
        unidad: this.unidadFinal,
        subcategoria_id: this.subId === '' ? null : Number(this.subId),
        marca: textoONull(this.marca),
        medida: textoONull(this.medida),
        codigo_barras: textoONull(this.codigoBarras),
        precio_costo: dineroONull(this.precioCosto),
        precio_oferta: dineroONull(this.precioOferta),
        imagen_url: textoONull(this.imagenUrl),
      };
      if (this.inventarioOn) {
        const min = decimal(this.stockMinimo);
        v.stock_minimo = Number.isFinite(min) ? min : 0;
      }
      if (this.compatOn) {
        v.moto_110 = this.moto110;
        v.moto_150 = this.moto150;
        v.moto_200 = this.moto200;
      }
      return v;
    },
    desdeProducto(p) {
      const dinero = (x) => (x === null || x === undefined ? null : Number(x).toFixed(2));
      return {
        nombre: String(p.nombre).trim(),
        descripcion: textoONull(p.descripcion),
        precio: Number(p.precio).toFixed(2),
        unidad: p.unidad,
        subcategoria_id: p.subcategoria_id ?? null,
        marca: textoONull(p.marca),
        medida: textoONull(p.medida),
        codigo_barras: textoONull(p.codigo_barras),
        precio_costo: dinero(p.precio_costo),
        precio_oferta: dinero(p.precio_oferta),
        imagen_url: textoONull(p.imagen_url),
        stock_minimo: Number(p.stock_minimo) || 0,
        moto_110: Boolean(p.moto_110),
        moto_150: Boolean(p.moto_150),
        moto_200: Boolean(p.moto_200),
      };
    },
    // Solo viajan los campos que cambiaron.
    diff() {
      const nuevo = this.valores();
      const patch = {};
      Object.keys(nuevo).forEach((k) => {
        if (nuevo[k] !== this.original[k]) patch[k] = nuevo[k];
      });
      return patch;
    },

    limpiarForm() {
      this.nombre = '';
      this.descripcion = '';
      this.precio = '';
      this.unidadSel = 'unidad';
      this.unidadOtro = '';
      this.subId = '';
      this.marca = '';
      this.medida = '';
      this.codigoBarras = '';
      this.precioCosto = '';
      this.precioOferta = '';
      this.imagenUrl = '';
      this.stockMinimo = '';
      this.moto110 = false;
      this.moto150 = false;
      this.moto200 = false;
    },
    cargarForm(p) {
      const dinero = (x) => (x === null || x === undefined ? '' : Number(x).toFixed(2));
      this.nombre = p.nombre;
      this.descripcion = p.descripcion || '';
      this.precio = dinero(p.precio);
      if (UNIDADES.includes(p.unidad)) {
        this.unidadSel = p.unidad;
        this.unidadOtro = '';
      } else {
        this.unidadSel = 'otro';
        this.unidadOtro = p.unidad;
      }
      this.subId = p.subcategoria_id === null || p.subcategoria_id === undefined ? '' : String(p.subcategoria_id);
      this.marca = p.marca || '';
      this.medida = p.medida || '';
      this.codigoBarras = p.codigo_barras || '';
      this.precioCosto = dinero(p.precio_costo);
      this.precioOferta = dinero(p.precio_oferta);
      this.imagenUrl = p.imagen_url || '';
      this.stockMinimo = String(Number(p.stock_minimo) || 0);
      this.moto110 = Boolean(p.moto_110);
      this.moto150 = Boolean(p.moto_150);
      this.moto200 = Boolean(p.moto_200);
    },
    abrirModal(def) {
      this.modal = def;
      this.errorModal = '';
      this.$nextTick(() => {
        if (this.$refs.campoNombre) this.$refs.campoNombre.focus();
      });
    },
    abrirNuevo() {
      this.limpiarForm();
      this.original = null;
      this.abrirModal({ modo: 'crear', id: null });
    },
    abrirEditar(ev) {
      const id = Number(ev.currentTarget.dataset.id);
      const p = this.productos.find((x) => x.id === id);
      if (!p) return;
      this.cargarForm(p);
      this.original = this.desdeProducto(p);
      this.abrirModal({ modo: 'editar', id });
    },
    cambioSub(ev) {
      this.subId = ev.currentTarget.value;
    },
    cerrarModal() {
      if (this.guardando) return;
      this.modal = null;
    },
    async guardar() {
      if (!this.puedeGuardar) return;
      const m = this.modal;
      this.guardando = true;
      this.errorModal = '';
      try {
        if (m.modo === 'crear') {
          await crearProducto(this.valores());
        } else {
          const patch = this.diff();
          if (Object.keys(patch).length > 0) await editarProducto(m.id, patch);
          else {
            this.modal = null;
            return;
          }
        }
        this.modal = null;
        await this.cargar(true);
      } catch (e) {
        this.errorModal = e.message || 'No se pudo guardar';
      } finally {
        this.guardando = false;
      }
    },

    // ── desactivar / reactivar ──
    get confirmAbierto() {
      return this.confirmar !== null;
    },
    get confirmTitulo() {
      return this.confirmar && this.confirmar.activar ? 'Reactivar producto' : 'Desactivar producto';
    },
    get confirmBoton() {
      return this.confirmar && this.confirmar.activar ? 'Reactivar' : 'Desactivar';
    },
    get confirmTexto() {
      const c = this.confirmar;
      if (!c) return '';
      if (c.activar) {
        return `¿Reactivar "${c.nombre}"? Vuelve a aparecer en el catálogo.`;
      }
      return `¿Desactivar "${c.nombre}"? Deja de aparecer en el catálogo y se puede reactivar cuando quieras.`;
    },
    get hayErrorConfirmar() {
      return this.errorConfirmar !== '';
    },
    pedirCambio(ev) {
      const el = ev.currentTarget;
      const id = Number(el.dataset.id);
      const p = this.productos.find((x) => x.id === id);
      if (!p) return;
      this.confirmar = { id, nombre: p.nombre, activar: el.dataset.activar === 'true' };
      this.errorConfirmar = '';
    },
    cancelarConfirmar() {
      if (this.guardando) return;
      this.confirmar = null;
    },
    async ejecutarCambio() {
      const c = this.confirmar;
      if (!c || this.guardando) return;
      this.guardando = true;
      this.errorConfirmar = '';
      try {
        await editarProducto(c.id, { activo: c.activar });
        this.confirmar = null;
        await this.cargar(true);
      } catch (e) {
        this.errorConfirmar = e.message || 'No se pudo completar la acción';
      } finally {
        this.guardando = false;
      }
    },
    // ── ajustar stock (B3.3) ──
    get ajusteAbierto() {
      return this.ajuste !== null;
    },
    get ajusteNombre() {
      return this.ajuste ? this.ajuste.nombre : '';
    },
    get ajusteUnidad() {
      return this.ajuste ? this.ajuste.unidad : '';
    },
    get ajPendiente() {
      return this.ajResultado === null;
    },
    get ajHecho() {
      return this.ajResultado !== null;
    },
    // Stock total del producto (suma de todos los locales), no el de un local.
    get ajStockTotal() {
      const a = this.ajuste;
      if (!a) return '';
      const p = this.productos.find((x) => x.id === a.id);
      const suf = a.unidad === 'unidad' ? '' : ` ${a.unidad}`;
      return p ? `${qty(p.stock)}${suf}` : '';
    },
    get ajResultadoTexto() {
      const r = this.ajResultado;
      return r ? `Stock total: ${r.antes} → ${r.despues}` : '';
    },
    get ajTipos() {
      return [
        { id: 'entrada', nombre: 'Entrada' },
        { id: 'salida', nombre: 'Salida' },
      ].map((t) => ({
        ...t,
        cls: t.id === this.ajTipo ? 'activo' : '',
        pressed: t.id === this.ajTipo ? 'true' : 'false',
      }));
    },
    elegirTipo(ev) {
      this.ajTipo = ev.currentTarget.dataset.tipo;
      this.ajError = '';
    },
    get opcionesAjLocal() {
      return this.locales.map((l) => ({
        id: l.id,
        nombre: l.nombre,
        selected: String(l.id) === String(this.ajLocal),
      }));
    },
    cambioAjLocal(ev) {
      this.ajLocal = ev.currentTarget.value;
      this.ajError = '';
    },
    get ajTexto() {
      return this.ajCantidad.trim().replace(',', '.');
    },
    get ajCantidadOk() {
      const t = this.ajTexto;
      const patron = this.ajusteUnidad === 'unidad' ? /^\d{1,7}$/ : /^\d{1,7}(\.\d{1,3})?$/;
      if (!patron.test(t)) return false;
      const n = Number(t);
      return n > 0 && n <= MAX_CANTIDAD;
    },
    get hayAjMensaje() {
      return this.ajTexto !== '' && !this.ajCantidadOk;
    },
    get ajMensaje() {
      return this.ajusteUnidad === 'unidad'
        ? 'Ingresá un número entero mayor a 0.'
        : 'Ingresá una cantidad mayor a 0, hasta 3 decimales.';
    },
    get hayAjError() {
      return this.ajError !== '';
    },
    get puedeGuardarAjuste() {
      return this.ajCantidadOk && this.ajLocal !== '' && !this.ajGuardando;
    },
    get noPuedeGuardarAjuste() {
      return !this.puedeGuardarAjuste;
    },
    get ajBoton() {
      return this.ajGuardando ? 'Guardando…' : 'Registrar ajuste';
    },
    async abrirAjuste(ev) {
      const id = Number(ev.currentTarget.dataset.id);
      const p = this.productos.find((x) => x.id === id);
      if (!p || !p.activo) return;
      this.ajuste = { id, nombre: p.nombre, unidad: p.unidad };
      this.ajTipo = 'entrada';
      this.ajCantidad = '';
      this.ajMotivo = '';
      this.ajError = '';
      this.ajResultado = null;
      this.ajLocal = '';
      try {
        if (this.locales.length === 0) {
          const r = await fetchLocales();
          this.locales = Array.isArray(r) ? r.filter((l) => l.activo !== false) : [];
        }
        if (!this.ajuste) return; // se cerro mientras cargaban los locales
        const propio = this.$store.session.usuario.local_id;
        const elegido = this.locales.find((l) => l.id === propio) || this.locales[0];
        if (elegido) this.ajLocal = String(elegido.id);
        else this.ajError = 'No hay locales activos. Creá uno antes de ajustar stock.';
      } catch (e) {
        if (this.ajuste) this.ajError = e.message || 'No se pudieron cargar los locales';
      }
      this.$nextTick(() => {
        if (this.$refs.campoCantidad) this.$refs.campoCantidad.focus();
      });
    },
    cerrarAjuste() {
      if (this.ajGuardando) return;
      this.ajuste = null;
      this.ajResultado = null;
    },
    async guardarAjuste() {
      if (!this.puedeGuardarAjuste) return;
      const a = this.ajuste;
      this.ajGuardando = true;
      this.ajError = '';
      // El backend espera la cantidad firmada: positiva entra, negativa sale.
      const magnitud = this.ajTexto;
      const cuerpo = {
        cantidad: this.ajTipo === 'salida' ? `-${magnitud}` : magnitud,
        local_id: Number(this.ajLocal),
      };
      const motivo = textoONull(this.ajMotivo);
      if (motivo !== null) cuerpo.motivo = motivo;
      try {
        const r = await ajustarStock(a.id, cuerpo);
        this.ajResultado = { antes: qty(r.stock_antes), despues: qty(r.stock_despues) };
        await this.cargar(true);
      } catch (e) {
        this.ajError = e.message || 'No se pudo registrar el ajuste';
      } finally {
        this.ajGuardando = false;
      }
    },
    cerrarTodo() {
      if (this.ajuste) this.cerrarAjuste();
      else if (this.confirmar) this.cancelarConfirmar();
      else this.cerrarModal();
    },
  }));
}
