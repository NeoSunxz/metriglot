import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The server checks which address was opened, so the proxy keeps it.
const server = {
  target: process.env.METRIGLOT_SERVER ?? 'http://127.0.0.1:8000',
  changeOrigin: false,
}

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    // Served by the Python server and part of its package.
    outDir: '../src/metriglot/app',
    emptyOutDir: true,
    assetsInlineLimit: 0, // the content security policy forbids data: addresses
    chunkSizeWarningLimit: 700,
  },
  server: { proxy: { '/api': server, '/model': server, '/mcp': server } },
})
