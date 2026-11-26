import { fileURLToPath } from 'node:url'
import { defineConfig, normalizePath, searchForWorkspaceRoot } from 'vite'
import vue from '@vitejs/plugin-vue'

const logoSource = '../logo-imajin-5.png'
const logoFile = fileURLToPath(new URL(logoSource, import.meta.url))

export default defineConfig({
  plugins: [vue(), {
    name: 'imajin-favicon',
    transformIndexHtml: {
      order: 'pre',
      handler(_html, { server }) {
        // Dev serves the allowed file directly; the HTML build fingerprints the relative URL.
        return [{
          tag: 'link',
          attrs: {
            rel: 'icon',
            type: 'image/png',
            href: server ? `/@fs/${normalizePath(logoFile)}` : logoSource,
          },
        }]
      },
    },
  }],
  resolve: { alias: { '@imajin-logo': logoFile } },
  server: {
    fs: { allow: [searchForWorkspaceRoot(fileURLToPath(new URL('.', import.meta.url))), logoFile] },
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: false,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8000',
        ws: true,
        changeOrigin: false,
      },
    },
  },
})
