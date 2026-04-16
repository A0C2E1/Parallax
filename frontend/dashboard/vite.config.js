import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: 'http://localhost:8768',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://localhost:8768',
        ws: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: true,
    chunkSizeWarningLimit: 500, // KB — warn for chunks over 500KB
    rollupOptions: {
      output: {
        manualChunks: {
          // MapLibre GL (~800KB) — largest dependency, cached independently
          'vendor-map': ['maplibre-gl'],
          // D3 (~300KB) — used by timeline and charts
          'vendor-d3': ['d3'],
          // React core (~150KB) — changes rarely, long cache lifetime
          'vendor-react': ['react', 'react-dom'],
          // State management
          'vendor-zustand': ['zustand'],
          // Icons (~200KB tree-shaken) — many icons used across components
          'vendor-icons': ['lucide-react'],
          // Date formatting
          'vendor-date': ['date-fns'],
          // Utility
          'vendor-util': ['clsx'],
        },
      },
    },
  },
});
