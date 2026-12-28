import Alpine from '@alpinejs/csp';
import '@fontsource/barlow/400.css';
import '@fontsource/barlow/500.css';
import '@fontsource/barlow/600.css';
import '@fontsource/barlow-condensed/500.css';
import '@fontsource/barlow-condensed/700.css';
import '@fontsource/barlow-condensed/900.css';
import '@fontsource/jetbrains-mono/400.css';
import '@fontsource/jetbrains-mono/500.css';
import './styles/main.css';
import './styles/password.css';
import './styles/pos-stock.css';
import './styles/usuarios.css';
import { registerStores } from './stores.js';
import { registerComponents } from './components.js';
import { registerDashboard } from './dashboard.js';
import { registerCategorias } from './categorias.js';
import { registerProductos } from './productos.js';
import { registerPos } from './pos.js';
import { registerHistorial } from './historial.js';
import { registerCierre } from './cierre.js';
import { registerPassword } from './password.js';
import { registerUsuarios } from './usuarios.js';
import { setUnauthorizedHandler } from './api.js';

registerStores(Alpine);
registerComponents(Alpine);
registerDashboard(Alpine);
registerCategorias(Alpine);
registerProductos(Alpine);
registerPos(Alpine);
registerHistorial(Alpine);
registerCierre(Alpine);
registerPassword(Alpine);
registerUsuarios(Alpine);

// Un 401 en cualquier pantalla cierra la sesion y vuelve al login.
setUnauthorizedHandler(() => {
  Alpine.store('session').clear();
  Alpine.store('router').guard();
});

Alpine.store('router').start();
Alpine.store('session')
  .start()
  .then(() => Alpine.store('router').guard());

Alpine.start();
