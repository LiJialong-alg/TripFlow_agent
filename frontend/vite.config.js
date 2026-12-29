import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 浏览器只访问本机 Vite。主 Agent 和三个 Agent Card 各自走已有的本机端口。
// 不对页面开放业务数据库、模型密钥或整个项目根目录。
const proxy = {
  '^/api/(chat|task)([?]|$)': {
    target: 'http://127.0.0.1:8000',
    rewrite: path => path.slice(4),
    timeout: 0,
    proxyTimeout: 0,
  },
}
for (const [name, port] of Object.entries({ hotel: 8001, traffic: 8002, finance: 8003 })) {
  proxy['^/agents/' + name + '$'] = {
    target: 'http://127.0.0.1:' + port,
    rewrite: () => '/.well-known/agent-card.json',
  }
}

export default defineConfig({
  plugins: [vue(), {
    name: 'tripflow-local-status',
    configureServer(server) {
      // 后端未单独提供健康检查。读取一个不存在的会话即可判断 /task 接口能否响应。
      server.middlewares.use('/api/status', async (_request, response) => {
        let online = false
        try {
          const result = await fetch('http://127.0.0.1:8000/task?user_id=preview&session_id=status',
            { signal: AbortSignal.timeout(3000) })
          const json = await result.json()
          online = result.ok || (result.status === 404 && Boolean(json.error))
        } catch { /* 主 Agent 未运行时显示离线。 */ }
        response.setHeader('Content-Type', 'application/json')
        response.end(JSON.stringify({ online }))
      })
    },
  }],
  server: { host: '127.0.0.1', port: 5173, strictPort: true, proxy },
})
