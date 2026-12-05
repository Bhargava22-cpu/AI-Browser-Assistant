import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/health':   'http://localhost:8000',
      '/command':  'http://localhost:8000',
      '/status':   'http://localhost:8000',
      '/user':     'http://localhost:8000',
      '/email':    'http://localhost:8000',
      '/calendar': 'http://localhost:8000',
      '/tasks':    'http://localhost:8000',
      '/ws': { target: 'ws://localhost:8000', ws: true },
    },
  },
})
