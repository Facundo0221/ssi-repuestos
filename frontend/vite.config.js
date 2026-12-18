import { defineConfig } from 'vite';

export default defineConfig({
  base: '/',
  build: {
    outDir: 'dist',
    sourcemap: false,
    target: 'es2022',
    // Sin data: URIs: la CSP (font-src 'self') las bloquearia.
    assetsInlineLimit: 0,
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      // Igual que produccion: el front llama a /api/... y el proxy saca el prefijo.
      '/api': {
        target: 'http://backend:8000',
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
});
