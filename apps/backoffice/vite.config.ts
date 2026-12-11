import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

const proxiedPaths = [
  '/auth',
  '/admin',
  '/documents',
  '/processing-runs',
  '/review-cases',
  '/intake-attempts',
  '/healthz',
]

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const target = env.VITE_API_PROXY_TARGET || 'http://127.0.0.1:8000'
  const proxy = Object.fromEntries(proxiedPaths.map((path) => [path, { target }]))

  return {
    plugins: [react()],
    server: { proxy },
    preview: { proxy },
  }
})
