import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Durante o desenvolvimento, chamadas a /api e /health vão para o backend (porta 8000).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes('node_modules')) return
          if (id.includes('lucide-react')) return 'vendor-icons'
          if (id.includes('@tanstack')) return 'vendor-query'
          if (id.includes('react-router') || id.includes('/react/') || id.includes('/react-dom/')) return 'vendor-react'
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8000',
      '/health': 'http://localhost:8000',
      '/site': 'http://localhost:8000', // Etapa 11: site de apresentação de cada clínica
      '/apresentacao': 'http://localhost:8000',
      '/venda': 'http://localhost:8000',
      '/vendas': 'http://localhost:8000', // apelido de /venda
    },
  },
})
