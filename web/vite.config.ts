import react from '@vitejs/plugin-react'
import fs from 'node:fs'
import path from 'node:path'
import { defineConfig, type Plugin } from 'vite'

const PROJECT_ROOT = path.resolve(__dirname, '..')

// 开发期把项目根目录的 data/、insights/、moments/ 静态目录挂到对应路径
function serveProjectDirs(): Plugin {
  return {
    name: 'serve-data-insights',
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = (req.url || '').split('?')[0]
        if (!url.startsWith('/data/') && !url.startsWith('/insights/') && !url.startsWith('/moments/')) return next()
        const file = path.resolve(PROJECT_ROOT, url.slice(1))
        const allowed = [path.join(PROJECT_ROOT, 'data'), path.join(PROJECT_ROOT, 'insights'), path.join(PROJECT_ROOT, 'moments')]
        if (!allowed.some((dir) => file === dir || file.startsWith(dir + path.sep))) {
          res.statusCode = 404
          res.end('not found')
          return
        }
        const target = fs.existsSync(file) && fs.statSync(file).isDirectory()
          ? path.join(file, 'index.html')
          : file
        if (fs.existsSync(target) && fs.statSync(target).isFile()) {
          const type = target.endsWith('.json') || target.endsWith('.js')
            ? target.endsWith('.js')
              ? 'application/javascript; charset=utf-8'
              : 'application/json; charset=utf-8'
            : 'text/html; charset=utf-8'
          res.setHeader('Content-Type', type)
          fs.createReadStream(target).pipe(res)
        } else {
          res.statusCode = 404
          res.end('not found')
        }
      })
    },
  }
}

export default defineConfig({
  plugins: [react(), serveProjectDirs()],
  server: { port: 5173 },
})
