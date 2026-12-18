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
import { registerStores } from './stores.js';
import { registerComponents } from './components.js';

registerStores(Alpine);
registerComponents(Alpine);

Alpine.store('router').start();
Alpine.store('session')
  .start()
  .then(() => Alpine.store('router').guard());

Alpine.start();
