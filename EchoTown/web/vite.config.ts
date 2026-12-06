import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const backend = loadEnv(mode, '.', 'ECHO_BACKEND_').ECHO_BACKEND_URL ?? 'http://127.0.0.1:8000'
  const proxy = {
    '/api': { target: backend },
    '/ws': { target: backend, ws: true },
  }
  return {
    plugins: [react()],
    server: { host: '0.0.0.0', port: 5173, strictPort: true, proxy },
    preview: { host: '0.0.0.0', port: 5173, strictPort: true, proxy },
  }
})
