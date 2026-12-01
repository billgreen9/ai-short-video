import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 开发：http://localhost:8011/editor/  →  /api 代理到后端 8010（同源，无跨域）
// 生产：构建产物输出到 ../static/editor，由 FastAPI 托管
export default defineConfig({
  base: '/editor/',
  plugins: [react()],
  server: {
    port: 8011,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8010',
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: '../static/editor',
    emptyOutDir: true,
  },
});
