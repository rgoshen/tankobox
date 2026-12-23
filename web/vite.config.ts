import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react()],
  // Only this folder's .env files are ever read, never one at the top of the repository.
  envDir: import.meta.dirname,
  build: {
    // The licences of what is bundled, served beside the app.
    license: { fileName: 'licenses/bundled.md' },
  },
  server: {
    // `pnpm dev` against a running server. The Host header is kept, so the origin check passes.
    proxy: { '/api': { target: 'http://127.0.0.1:8080', changeOrigin: false } },
  },
  test: {
    environment: 'jsdom',
    environmentOptions: { jsdom: { url: 'http://localhost/' } },
    setupFiles: './src/test/setup.ts',
  },
})
