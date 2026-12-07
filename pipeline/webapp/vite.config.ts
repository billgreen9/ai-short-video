import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 构建产物直接落到 app/studio，由 FastAPI 挂到 /studio（同源，免 CORS）
export default defineConfig({
  base: '/studio/',
  plugins: [react()],
  build: { outDir: '../app/studio', emptyOutDir: true },
  server: {
    port: 5175,
    proxy: { '/api': 'http://127.0.0.1:8012', '/media': 'http://127.0.0.1:8012' },
  },
});
