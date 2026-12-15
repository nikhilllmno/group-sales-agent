import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Local dev: /gsa is proxied to the FastAPI backend. Hosted: VITE_GSA_API_URL points at it.
export default defineConfig({
  base: process.env.CONSOLE_BASE ?? '/',  // '/console/' when bundled into the Dextr dashboard site
  plugins: [react(), tailwindcss()],
  server: { port: 5174, proxy: { '/gsa': { target: 'http://localhost:8010', changeOrigin: true } } },
})
