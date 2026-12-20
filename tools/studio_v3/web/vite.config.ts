import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5174,
    proxy: {
      '/api/v3': { target: 'http://127.0.0.1:4176', changeOrigin: false },
      '/fonts': { target: 'http://127.0.0.1:4176', changeOrigin: false },
    },
  },
})
