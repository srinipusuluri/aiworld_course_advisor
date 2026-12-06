import { defineConfig } from 'vite';

// Builds dist/widget.js (single IIFE). Run AFTER `vite build` (emptyOutDir is off so the app stays in dist/).
export default defineConfig({
  build: {
    outDir: 'dist',
    emptyOutDir: false,
    target: 'es2020',
    lib: { entry: 'src/widget/widget.ts', name: 'AivuAdvisorWidget', formats: ['iife'], fileName: () => 'widget.js' },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
