import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vitejs.dev/config/
export default defineConfig({
    plugins: [react()],
    //base: '/hr/',
    allowedHosts: ['localhost:8000'],
    server: {
        port: 5173,
        host: true,
        hmr: {
            overlay: false
        },
        watch: {
            usePolling: false
        },
        strictPort: true,
    },
    test: {
        globals: true,
        environment: 'jsdom',
        setupFiles: './src/test/setup.js',
    }
})
