import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'IAC_');
  const proxy = {
    target: env.IAC_BACKEND_URL || 'http://127.0.0.1:8000',
    // Preserve the browser-facing Host so FastAPI can verify same-origin requests.
    changeOrigin: false,
    configure(proxy: Parameters<NonNullable<import('vite').ProxyOptions['configure']>>[0]) {
      proxy.on('proxyReq', (proxyReq, request) => {
        if (env.IAC_API_TOKEN && !request.headers.authorization) proxyReq.setHeader('Authorization', `Bearer ${env.IAC_API_TOKEN}`);
      });
    },
  };
  return {
    plugins: [react()],
    server: {
      host: '127.0.0.1',
      port: 5173,
      strictPort: true,
      proxy: { '/api': proxy, '/healthz': proxy },
    },
  };
});
