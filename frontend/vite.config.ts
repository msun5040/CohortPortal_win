import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// A second instance runs the same client against a different API. Both ports
// come from the environment, so scripts/run-plga.ps1 can stand one up beside
// the main portal without either touching the other.
const API_PORT = process.env.PORTAL_API_PORT ?? '8010'
const target = `http://127.0.0.1:${API_PORT}`

export default defineConfig({
  plugins: [react()],
  server: {
    port: Number(process.env.PORTAL_WEB_PORT ?? 5180),
    strictPort: true,
    proxy: {
      // Same-origin in dev so the session cookie is sent without CORS credentials.
      '/api': { target, changeOrigin: true },
      '/health': { target, changeOrigin: true },
    },
  },
})
