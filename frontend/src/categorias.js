import {
  fetchCategorias,
  fetchSubcategorias,
  crearCategoria,
  crearSubcategoria,
  editarCategoria,
  eliminarCategoria,
  editarSubcategoria,
  eliminarSubcategoria,
} from './api.js';
import { plural } from './format.js';

const porNombre = (a, b) => a.nombre.localeCompare(b.nombre, 'es-AR');

// Pantalla Categorias (B3.1): categorias con sus subcategorias; crear, editar y eliminar.
// Los botones de cada fila llevan data-tipo y data-id y los handlers los leen del evento:
// el build CSP de Alpine no admite argumentos en los templates.
export function registerCategorias(Alpine) {
  Alpine.data('categorias', () => ({
    lista: [], // [{ id, nombre, subs: [{ id, nombre }] }]
    loading: true,
    error: '',
    modal: null, // { tipo: 'categoria' | 'subcategoria', modo: 'crear' | 'editar', id, categoriaId }
    nombre: '',
    guardando: false,
    errorModal: '',
    confirmar: null, // { tipo, id, nombre }
    errorConfirmar: '',

    init() {
      this.cargar(false);
    },

    // 1 pedido de categorias + 1 de subcategorias por cada una.
    async cargar(silencioso) {
      if (!silencioso) this.loading = true;
      this.error = '';
      try {
        const cats = await fetchCategorias();
        const subs = await Promise.all(cats.map((c) => fetchSubcategorias(c.id)));
        this.lista = cats
          .map((c, i) => ({
            id: c.id,
            nombre: c.nombre,
            subs: subs[i].map((s) => ({ id: s.id, nombre: s.nombre })).sort(porNombre),
          }))
          .sort(porNombre);
      } catch (e) {
        this.error = e.message || 'No se pudieron cargar las categorías';
      } finally {
        this.loading = false;
      }
    },

    // ── getters para el template ──
    get hayError() {
      return this.error !== '';
    },
    get vacio() {
      return !this.loading && this.error === '' && this.lista.length === 0;
    },
    get tarjetas() {
      return this.lista.map((c) => ({
        id: c.id,
        nombre: c.nombre,
        subs: c.subs,
        sinSubs: c.subs.length === 0,
        resumen: plural(c.subs.length, 'subcategoría', 'subcategorías'),
      }));
    },
    get modalAbierto() {
      return this.modal !== null;
    },
    get modalTitulo() {
      if (!this.modal) return '';
      const que = this.modal.tipo === 'categoria' ? 'categoría' : 'subcategoría';
      return (this.modal.modo === 'crear' ? 'Nueva ' : 'Editar ') + que;
    },
    get modalContexto() {
      const m = this.modal;
      if (!m || m.tipo !== 'subcategoria' || m.modo !== 'crear') return '';
      const cat = this.lista.find((c) => c.id === m.categoriaId);
      return cat ? `En ${cat.nombre}` : '';
    },
    get hayContexto() {
      return this.modalContexto !== '';
    },
    get modalBoton() {
      return this.guardando ? 'Guardando…' : 'Guardar';
    },
    get puedeGuardar() {
      return this.nombre.trim() !== '' && !this.guardando;
    },
    get noPuedeGuardar() {
      return !this.puedeGuardar;
    },
    get hayErrorModal() {
      return this.errorModal !== '';
    },
    get confirmAbierto() {
      return this.confirmar !== null;
    },
    get confirmTexto() {
      const c = this.confirmar;
      if (!c) return '';
      if (c.tipo === 'categoria') {
        return `¿Eliminar la categoría "${c.nombre}"? Se eliminan también sus subcategorías.`;
      }
      return `¿Eliminar la subcategoría "${c.nombre}"?`;
    },
    get hayErrorConfirmar() {
      return this.errorConfirmar !== '';
    },

    // ── helpers ──
    datos(ev) {
      const el = ev.currentTarget;
      return { tipo: el.dataset.tipo, id: Number(el.dataset.id) };
    },
    buscarSub(id) {
      for (const c of this.lista) {
        const s = c.subs.find((x) => x.id === id);
        if (s) return s;
      }
      return null;
    },
    abrirModal(def, nombre) {
      this.modal = def;
      this.nombre = nombre;
      this.errorModal = '';
      this.$nextTick(() => {
        if (this.$refs.campoNombre) this.$refs.campoNombre.focus();
      });
    },

    // ── acciones ──
    abrirNuevaCategoria() {
      this.abrirModal({ tipo: 'categoria', modo: 'crear', id: null, categoriaId: null }, '');
    },
    abrirNuevaSub(ev) {
      const { id } = this.datos(ev);
      this.abrirModal({ tipo: 'subcategoria', modo: 'crear', id: null, categoriaId: id }, '');
    },
    abrirEditar(ev) {
      const { tipo, id } = this.datos(ev);
      const actual = tipo === 'categoria' ? this.lista.find((c) => c.id === id) : this.buscarSub(id);
      if (!actual) return;
      this.abrirModal({ tipo, modo: 'editar', id, categoriaId: null }, actual.nombre);
    },
    cerrarModal() {
      if (this.guardando) return;
      this.modal = null;
    },
    async guardar() {
      if (!this.puedeGuardar) return;
      const m = this.modal;
      const nombre = this.nombre.trim();
      this.guardando = true;
      this.errorModal = '';
      try {
        if (m.tipo === 'categoria' && m.modo === 'crear') await crearCategoria(nombre);
        else if (m.tipo === 'categoria') await editarCategoria(m.id, nombre);
        else if (m.modo === 'crear') await crearSubcategoria(m.categoriaId, nombre);
        else await editarSubcategoria(m.id, nombre);
        this.modal = null;
        await this.cargar(true);
      } catch (e) {
        this.errorModal = e.message || 'No se pudo guardar';
      } finally {
        this.guardando = false;
      }
    },
    pedirEliminar(ev) {
      const { tipo, id } = this.datos(ev);
      const actual = tipo === 'categoria' ? this.lista.find((c) => c.id === id) : this.buscarSub(id);
      if (!actual) return;
      this.confirmar = { tipo, id, nombre: actual.nombre };
      this.errorConfirmar = '';
    },
    cancelarConfirmar() {
      if (this.guardando) return;
      this.confirmar = null;
    },
    async eliminar() {
      const c = this.confirmar;
      if (!c || this.guardando) return;
      this.guardando = true;
      this.errorConfirmar = '';
      try {
        if (c.tipo === 'categoria') await eliminarCategoria(c.id);
        else await eliminarSubcategoria(c.id);
        this.confirmar = null;
        await this.cargar(true);
      } catch (e) {
        this.errorConfirmar = e.message || 'No se pudo eliminar';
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
