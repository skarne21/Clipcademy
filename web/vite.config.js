import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { resolve } from 'node:path'

// Local: `python learning/app.py` (biology app only) or `python learning/server.py` (everything, incl. courses).
// Against the hosted API: API_TARGET=https://clipcademy.pythonanywhere.com npm run dev
// React app (final refresh): /app.html. With VITE_API_MODE=mock it answers every call from src/app/api/mock.js.
const target = process.env.API_TARGET ?? 'http://localhost:8000'
const apiPaths = ['/topics', '/questions', '/attempts', '/events', '/video-jobs', '/media',
  '/teacher/', '/courses/', '/course-media',
  // planning/FINAL_REFRESH_API_CONTRACT.md
  '/auth/', '/classes', '/units/', '/catalog', '/feedback', '/waitlist', '/admin/', '/testimonials']

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(apiPaths.map((p) => [p, { target, changeOrigin: true }])),
    fs: { allow: ['..'] }, // samples mode reads ../learning/samples
  },
  build: {
    rollupOptions: {
      input: {
        main: resolve(import.meta.dirname, 'index.html'),
        teach: resolve(import.meta.dirname, 'teach.html'),
        class: resolve(import.meta.dirname, 'class.html'),
        home: resolve(import.meta.dirname, 'home.html'),
        app: resolve(import.meta.dirname, 'app.html'),
      },
    },
  },
  test: {
    environment: 'jsdom',
    include: ['src/app/**/*.test.{js,jsx}'],
    setupFiles: ['src/app/test/setup.js'],
    restoreMocks: true,
  },
})
