import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In development /api is forwarded to the Python server (server.py).
// In production set VITE_API_URL to wherever server.py is hosted.
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    allowedHosts: true,
    proxy: {
      '/api': process.env.UDG_API_PROXY ?? 'http://127.0.0.1:8000',
    },
  },
})
