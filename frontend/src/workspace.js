import { computed, reactive, ref } from 'vue'

// 后端按用户和会话隔离记忆。为当前浏览器分配匿名标识，始终复用它，
// 不把登录信息、模型密钥或服务器数据库密码放到前端。
function read(key, fallback) {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback }
  catch { return fallback }
}
const user = read('tripflow-user', 'web-' + crypto.randomUUID())
const sessions = ref(read('tripflow-chats', []))
const selected = ref(read('tripflow-selected', null))
const current = computed(() => sessions.value.find(item => item.id === selected.value))
const status = reactive({ main: null, hotel: null, traffic: null, finance: null })
const warning = ref('')
const pending = new Set()
const remember = () => {
  try {
    localStorage.setItem('tripflow-user', JSON.stringify(user))
    localStorage.setItem('tripflow-chats', JSON.stringify(sessions.value))
    localStorage.setItem('tripflow-selected', JSON.stringify(selected.value))
  } catch {
    warning.value = '浏览器存储空间不足，本次对话列表可能无法保留。'
  }
}
remember()

// 后端只提供单个会话的最新任务。历史对话列表由当前浏览器维护。
function select(id) {
  selected.value = id
  remember()
}
function startChat() { select(null) }
const taskUrl = id => '/api/task?' + new URLSearchParams({ user_id: user, session_id: id })

async function checkServices() {
  await Promise.all(Object.keys(status).map(async key => {
    try {
      const isMain = key === 'main'
      const response = await fetch(isMain ? '/api/status' : '/agents/' + key,
        { signal: AbortSignal.timeout(4500) })
      const value = await response.json()
      status[key] = isMain ? value.online === true : response.ok && value.skills?.some(skill => skill.id === 'query_' + key)
    } catch { status[key] = false }
  }))
}

// POST 负责发起任务，GET 只用于读取进度。刷新页面后只恢复轮询，避免重复提交。
function update(turn, result) {
  Object.assign(turn, {
    task: result.task_id, state: result.state, answer: result.answer,
    plan: result.plan || [], intent: result.intent, error: '',
  })
  remember()
}
async function watchProgress(session, turn, resume = false) {
  const before = turn.before
  let missed = 0
  while (turn.state === 'running') {
    await new Promise(resolve => setTimeout(resolve, resume ? 1200 : 2000))
    if (turn.state !== 'running') break
    try {
      const response = await fetch(taskUrl(session.id), { signal: AbortSignal.timeout(8000) })
      if (!response.ok) throw new Error()
      const task = await response.json()
      if (turn.state !== 'running') break
      // 主 Agent 正在规划时，GET 可能仍返回上一次已结束的任务。
      if (task.task_id === before && task.state !== 'running' && !turn.seenRunning) {
        missed++
      } else {
        if (task.state === 'running') turn.seenRunning = true
        update(turn, task)
        missed = 0
      }
    } catch { missed++ }
    if (turn.state !== 'running') break
    if ((resume || !pending.has(turn.id)) && missed >= 35) {
      turn.error = '暂时无法恢复任务，请稍后重新查看。'
      turn.state = 'unknown'
      remember()
    }
  }
}
function recover(session) {
  const turn = session.turns.at(-1)
  if (!turn || pending.has(turn.id)) return
  turn.state = 'running'
  turn.error = ''
  watchProgress(session, turn, true)
}
async function send(text, mode) {
  if (!text.trim() || current.value?.turns.at(-1)?.state === 'running') return
  if (!current.value) {
    selected.value = crypto.randomUUID()
    sessions.value.unshift({ id: selected.value, title: text.trim().slice(0, 36), turns: [] })
  }
  const session = current.value
  const prior = session.turns.at(-1)
  const time = Date.now()
  session.updated = time
  session.turns.push({
    id: crypto.randomUUID(), text, time, state: 'running', before: prior?.task,
    mode, plan: [], answer: '', error: '',
  })
  const turn = session.turns.at(-1)
  pending.add(turn.id)
  remember()
  watchProgress(session, turn)
  try {
    // 定向提问通过自然语言交代查询范围，仍由主 Agent 统一处理和记录。
    const message = mode ? '请只查询' + mode + '相关内容。' + text : text
    const res = await fetch('/api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ user_id: user, session_id: session.id, message }),
    })
    const data = await res.json()
    if (turn.state !== 'running') return
    if (res.ok && data.task_id) {
      status.main = true
      update(turn, data)
    } else {
      turn.state = 'error'
      turn.error = data.error || '查询暂时无法完成，请稍后再试。'
    }
  } catch {
    // 运行中主服务重启时，旧连接会断开。已有任务继续通过 GET 取回。
    if (turn.state === 'running' && !turn.task) {
      turn.state = 'unknown'
      turn.error = '主服务连接中断，可尝试恢复任务。'
    }
    checkServices()
  } finally {
    pending.delete(turn.id)
    remember()
  }
}

export { sessions, current, status, warning, startChat, select, send, checkServices, recover }
