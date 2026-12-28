import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'

const reactRoot = fileURLToPath(new URL('./node_modules/react', import.meta.url))
const reactDomRoot = fileURLToPath(new URL('./node_modules/react-dom', import.meta.url))

export default defineConfig({
  plugins: [react()],
  resolve: {
    dedupe: ['react', 'react-dom'],
    alias: [
      { find: /^react$/, replacement: reactRoot },
      { find: /^react\/(.+)$/, replacement: `${reactRoot}/$1` },
      { find: /^react-dom$/, replacement: reactDomRoot },
      { find: /^react-dom\/(.+)$/, replacement: `${reactDomRoot}/$1` },
    ],
  },
  build: {
    // 지원하는 브라우저의 아래쪽. Vite 8 의 기본값(Chrome · Edge 111, Safari 16.4)으로 올라가면 지금 되던
    // 옛 Mac 의 Safari 에서 화면이 안 뜰 수 있어, Vite 5 때의 기본값을 그대로 둔다
    target: ['chrome87', 'edge88', 'firefox78', 'safari14'],
  },
  server: {
    host: '127.0.0.1',
    port: 5174,
    proxy: {
      '/api/v3': { target: 'http://127.0.0.1:4176', changeOrigin: false },
      '/fonts': { target: 'http://127.0.0.1:4176', changeOrigin: false },
    },
  },
})
