<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  PanelLeft, ChevronDown, ChevronRight, X, Check,
  CircleHelp, RefreshCw, ArrowUp, ArrowUpRight, ArrowDown,
  MessageSquare, Search, ListChecks, Building2, TrainFront,
  Wallet, Sparkles, CalendarDays, Copy, LoaderCircle, CircleCheck, CircleAlert, Circle,
  Settings2, Route, Network, SquarePen, Menu, UserRound,
} from 'lucide-vue-next'
import { sessions, current, status, warning, startChat, select, send, checkServices, recover } from './workspace'
import ScenarioIcon from './ScenarioIcon.vue'
import MarkdownIt from 'markdown-it'

// 将模型生成的标题、表格和列表整理成可读排版。禁用原始 HTML、外链与远程图片。
const md = new MarkdownIt({ html: false, breaks: true }).disable(['link', 'image', 'autolink'])
function formatAnswer(answer) {
  return md.render(answer
    .replace(/^【([^】\n]{1,20})】/gm, '\n#### $1\n')
    .replace(/^([一二三四五六七八九十]+、[^。\n]{1,52})$/gm, '#### $1'))
}

const agents = [
  { key: 'hotel', name: '酒店助手', scope: '酒店', icon: Building2, theme: 'purple', note: '酒店、房型与住宿订单' },
  { key: 'traffic', name: '交通助手', scope: '交通', icon: TrainFront, theme: 'blue', note: '高铁、航班与已订车票' },
  { key: 'finance', name: '财务助手', scope: '财务', icon: Wallet, theme: 'orange', note: '差旅标准、预算与费用' },
]
const byKey = Object.fromEntries(agents.map(x => [x.key, x]))
const scenarios = [
  { key: 'trip', title: '行程规划', subtitle: '交通、住宿一站安排', text: '我是 P5 员工，2027 年 1 月 6 日从武汉去上海出差三天，请按差旅标准安排往返高铁和两晚酒店，汇总费用。' },
  { key: 'hotel', title: '酒店查询', subtitle: '筛选符合标准的住宿', text: '查询上海浦东新区 2027 年 1 月 6 日入住、1 月 8 日退房的双床房，每晚不超过 500 元。' },
  { key: 'traffic', title: '交通查询', subtitle: '查询高铁与航班余票', text: '查询 2027 年 1 月 6 日上午武汉到上海的高铁二等座，票价不超过 400 元。' },
  { key: 'finance', title: '差旅标准', subtitle: '了解补贴与报销限额', text: 'P5 员工去上海出差，住宿、交通和每日补贴标准分别是多少？' },
]
const prompts = [
  ['下周一从武汉去上海出差三天，按 P5 标准规划行程', '查询上海虹桥站 2 公里内有停车场的酒店', '帮我核对出差单 TF2027010610001 的费用明细'],
  ['查询 2027 年 1 月 6 日上海飞北京的经济舱', '研发部 2027 年还有多少可用差旅预算？', '查询工号 10001 在 2027 年去上海的差旅记录'],
  ['P5 员工在北京的住宿上限和每日补贴是多少？', '查一下出差单 TF2027010610001 的往返车票和机票', '记住我的偏好，以后出差优先选择高铁二等座'],
]
const groups = ['今天', '昨天', '更早']
const getGroup = stamp => {
  const start = new Date().setHours(0,0,0,0)
  return groups[stamp >= start ? 0 : stamp >= start - 86400000 ? 1 : 2]
}
const clock = time => new Date(time).toLocaleTimeString('zh-CN', { hour:'2-digit', minute:'2-digit', hour12:false })
const ordered = computed(() => [...sessions.value].sort((a,b) => b.updated - a.updated))
const history = computed(() => ordered.value.filter(s => !search.value ||
  s.turns.some(t => (t.text + t.answer).toLowerCase().includes(search.value.toLowerCase()))))
const taskList = computed(() => ordered.value.flatMap(s => s.turns.map(turn => ({ turn, chat:s.id })))
  .sort((a,b) => b.turn.time - a.turn.time))
const collapsed = ref(false)
const drawer = ref(false)
const modal = ref('')
const search = ref('')
const page = ref(0)
const mode = ref(null)
const text = ref('')
const input = ref()
const calendar = ref()
const scroll = ref()
const pop = ref('')
const copied = ref('')
const bottom = ref(true)
const last = computed(() => current.value?.turns.at(-1))
const busy = computed(() => last.value?.state === 'running')
const states = { running:'执行中', completed:'已完成', input_required:'待补充', failed:'执行失败',
  error:'请求失败', pending:'等待中', unknown:'连接中断' }
const allOnline = computed(() => Object.values(status).every(Boolean))
const checking = ref(false)
async function refresh() { checking.value = true; await checkServices(); checking.value = false }
function close() { pop.value = ''; drawer.value = false; modal.value = '' }
function dialog(name) {
  close()
  modal.value = name
  search.value = ''
  if (name === '搜索对话') nextTick(() => document.querySelector('.searchbox input')?.focus())
}
function resize() {
  if (!input.value) return
  input.value.style.height = 'auto'
  input.value.style.height = Math.min(input.value.scrollHeight, 150) + 'px'
}
function focus() { nextTick(() => { input.value?.focus(); resize() }) }
function choose(item) { mode.value = item; pop.value = ''; focus() }
function jump(id, turn) {
  close()
  if (id) select(id)
  else startChat()
  text.value = ''
  mode.value = agents.find(a => a.scope === current.value?.turns.at(-1)?.mode) || null
  nextTick(() => {
    if (!id) scroll.value.scrollTop = 0
    else if (turn) document.getElementById(turn)?.scrollIntoView({ block: 'start' })
    else down()
    resize()
  })
}
function draft(prompt, agent = null) {
  if (current.value && modal.value === '个人偏好') jump(null)
  close()
  text.value = prompt
  choose(agent)
}
function pickAgent(agent) {
  if (current.value) jump(null)
  close()
  choose(agent)
}
function down() { if (scroll.value) scroll.value.scrollTop = scroll.value.scrollHeight }
function onScroll() {
  const el = scroll.value
  bottom.value = el.scrollHeight - el.clientHeight - el.scrollTop < 90
}
function submit() {
  if (!text.value.trim() || busy.value) return
  const msg = text.value.trim()
  text.value = ''
  pop.value = ''
  send(msg, mode.value?.scope || '')
  nextTick(() => { resize(); down() })
}
function key(event) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault()
    submit()
  }
}
function shortcut(event) {
  if (event.key === 'Escape') close()
  if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    dialog('搜索对话')
  }
}
async function copy(turn) {
  try {
    await navigator.clipboard.writeText(turn.answer)
    copied.value = turn.id
    setTimeout(() => { copied.value = '' }, 1600)
  } catch { warning.value = '浏览器未允许复制，请选中文字后复制。' }
}
function addDate() {
  if (!calendar.value.value) return
  const el = input.value
  text.value = text.value.slice(0, el.selectionStart) + calendar.value.value + ' ' + text.value.slice(el.selectionEnd)
  calendar.value.value = ''
  focus()
}
function retry(turn) {
  if (turn.state === 'unknown') recover(current.value)
  else if (turn.state === 'failed') { text.value = '重试'; submit() }
  else draft(turn.text)
}
// 只展示后端公开的步骤与状态。用户正在阅读历史消息时，保留当前滚动位置。
watch(() => [last.value?.answer, last.value?.plan?.length, last.value?.state], () => {
  if (!current.value || !bottom.value) return
  nextTick(() => {
    if (last.value?.answer) document.getElementById(last.value.id)?.scrollIntoView({block:'start'})
    else down()
  })
})
let timer
onMounted(() => {
  refresh()
  timer = setInterval(refresh, 45000)
  sessions.value.filter(s => s.turns.at(-1)?.state === 'running').forEach(recover)
  document.addEventListener('keydown', shortcut)
  if (current.value) down()
})
onUnmounted(() => { clearInterval(timer); document.removeEventListener('keydown', shortcut) })
</script>

<template>
  <div class="shell" :class="{ collapsed, drawer }" @click="pop=''">
    <div v-if="drawer" class="veil mobile" @click="close"></div>
    <aside>
      <div class="brand"><img src="/mark.svg" alt="">TripFlow
        <button class="icon mobile" aria-label="收起菜单" @click="close"><X/></button>
      </div>
      <div class="nav">
        <button class="new" @click="jump(null); focus()"><SquarePen/>新建对话<span>＋</span></button>
        <button class="navitem" @click="dialog('搜索对话')"><Search/>搜索对话<kbd>Ctrl K</kbd></button>
        <button class="navitem" @click="dialog('任务记录')"><ListChecks/>任务记录</button>
        <div class="line"></div>
        <div class="caption">协作智能体<span class="num">3</span></div>
        <button v-for="a in agents" :key="a.key" class="navitem bot" :class="{active:mode?.key===a.key}" @click="pickAgent(a)">
          <span class="mini" :class="a.theme"><component :is="a.icon"/></span>{{a.name}}
          <i class="dot" :class="{on:status[a.key]}" :title="status[a.key]?'已连接':'未连接'"></i>
        </button>
        <div class="line"></div>
        <div class="caption recent">最近对话</div>
        <button v-for="s in ordered" :key="s.id" class="navitem thread" :class="{active: current?.id===s.id}" @click="jump(s.id)">
          <MessageSquare/><span>{{s.title}}</span>
        </button>
        <p v-if="!ordered.length" class="emptyNav">暂无对话记录</p>
      </div>
      <button class="profile" @click="dialog('个人偏好')">
        <span class="avatar"><UserRound/></span><span><b>差旅用户</b><small>个人工作空间</small></span>
        <Settings2/>
      </button>
    </aside>
    <main>
      <header>
        <button class="icon desktop" aria-label="切换侧栏" @click="collapsed=!collapsed"><PanelLeft/></button>
        <button class="icon mobile" aria-label="打开菜单" @click="drawer=true"><Menu/></button>
        <span class="vline"></span><button class="crumb" @click="jump(null)">工作台</button><ChevronRight class="chev"/>
        <b class="pageTitle">{{current?.title || '智能对话'}}</b>
        <span class="spacer"></span>
        <button class="status" @click="dialog('服务状态'); refresh()"><i class="dot" :class="{on:allOnline}"></i>
          {{allOnline?'系统在线':checking?'正在连接':'检查连接'}}</button>
        <span class="vline"></span>
        <button class="icon" title="使用帮助" aria-label="使用帮助" @click="dialog('使用帮助')"><CircleHelp/></button>
      </header>
      <div ref="scroll" class="scroll" :class="{ chatting:current }" @scroll="onScroll">
        <div v-if="current" class="messages wrap">
          <article v-for="t in current.turns" :key="t.id" :id="t.id">
            <div class="userText">{{t.text}}</div>
            <div class="speaker"><img src="/mark.svg" alt="">TripFlow <small>{{clock(t.time)}}</small></div>
            <details v-if="t.plan?.length" class="plan" :open="t.state==='running' || t.state==='input_required'">
              <summary><Network/>执行计划<span>{{t.plan.filter(p=>p.state==='completed').length}} / {{t.plan.length}}</span><ChevronDown/></summary>
              <section v-for="s in t.plan" :key="s.step" :class="s.state">
                <CircleCheck v-if="s.state==='completed'"/><LoaderCircle v-else-if="s.state==='running'" class="spin"/>
                <CircleAlert v-else-if="s.state!=='pending'"/><Circle v-else/>
                <div><strong>{{byKey[s.agent]?.name}}</strong> · {{states[s.state]}}<p>{{s.goal}}</p>
                  <small v-if="s.depends_on.length">依赖步骤 {{s.depends_on.join('、')}}</small>
                </div>
              </section>
            </details>
            <div v-if="t.state==='running'" class="thinking"><LoaderCircle class="spin"/>{{!t.plan?.length?'正在理解需求并制定计划…':t.plan.every(s=>s.state==='completed')?'正在汇总查询结果…':'正在协同查询…'}}</div>
            <div v-else class="response" aria-live="polite">
              <div v-if="t.error" class="answer">{{t.error}}</div>
              <div v-else class="answer" v-html="formatAnswer(t.answer)"></div>
              <div class="actions">
                <button v-if="t.answer" @click="copy(t)"><Check v-if="copied===t.id"/><Copy v-else/>{{copied===t.id?'已复制':'复制'}}</button>
                <button v-if="t===last && ['failed','error','unknown'].includes(t.state)" @click="retry(t)"><RefreshCw/>{{t.state==='unknown'?'恢复任务':'重试'}}</button>
                <button v-if="t===last && t.state==='input_required'" @click="focus"><SquarePen/>补充信息</button>
              </div>
            </div>
          </article>
          <button v-if="!bottom" class="icon jump" aria-label="回到底部" @click="down"><ArrowDown/></button>
        </div>
        <div v-else class="hero wrap">
          <div class="art"></div>
          <div class="welcome">
            <div class="eyebrow"><Sparkles/>TRIPFLOW AI</div>
            <h1>今天，想去<span>哪里出差？</span></h1>
            <p>告诉我出行计划，我来查交通、找住宿、核对差旅标准。</p>
          </div>
        </div>
        <div class="composeOuter" :class="{dock:current}">
          <div class="composer wrap">
            <textarea ref="input" v-model="text" rows="2" maxlength="3900" @input="resize" @keydown="key"
              aria-label="差旅需求" :placeholder="last?.state==='input_required'?'补充上次查询所需的信息…':mode?'向'+mode.name+'提问…':'输入你的差旅需求，例如「下周一去上海出差三天，帮我规划行程」'"></textarea>
            <div class="tools">
              <div class="popoverHost" @click.stop>
                <button class="routing" @click="pop=pop==='mode'?'':'mode'" :aria-expanded="pop==='mode'">
                  <component :is="mode?.icon || Network"/>{{mode?.name || '智能调度'}}<ChevronDown/>
                </button>
                <div v-if="pop==='mode'" class="popover">
                  <button @click="choose(null)"><Network/><span>智能调度<small>自动协调多个智能体</small></span><Check v-if="!mode"/></button>
                  <button v-for="a in agents" :key="a.key" @click="choose(a)"><component :is="a.icon"/><span>{{a.name}}<small>{{a.note}}</small></span><Check v-if="mode===a || mode?.key===a.key"/></button>
                </div>
              </div>
              <span class="vline"></span>
              <button class="icon date" aria-label="插入日期" title="插入日期" @click="calendar.showPicker()"><CalendarDays/><input type="date" ref="calendar" tabindex="-1" @change="addDate" min="2026-09-29" max="2027-06-26"></button>
              <span class="spacer"></span>
              <span class="keyhint">{{busy?'查询中':'Enter 发送'}}</span>
              <button class="submit" aria-label="发送" :disabled="busy || !text.trim()" @click="submit"><LoaderCircle v-if="busy" class="spin"/><ArrowUp v-else/></button>
            </div>
          </div>
          <div v-if="current" class="foot">AI 生成内容仅供参考，班次与酒店均为模拟数据</div>
        </div>
        <div v-if="!current" class="welcomeLower wrap">
          <div class="sectionTitle">快捷场景</div>
          <div class="scenarios">
            <button v-for="item in scenarios" :key="item.key" class="scenario" @click="draft(item.text,byKey[item.key])">
              <ScenarioIcon :kind="item.key"/><ArrowUpRight/>
              <b>{{item.title}}</b><span>{{item.subtitle}}</span>
            </button>
          </div>
          <div class="sectionTitle examples">试试这样问<button @click="page=(page+1)%prompts.length"><RefreshCw/>换一批</button></div>
          <div class="questions">
            <button v-for="(q,i) in prompts[page]" :key="q" @click="draft(q)">
              <component :is="[Route,Building2,Wallet][i]"/><span>{{q}}</span><ArrowUpRight/>
            </button>
          </div>
        </div>
        <div v-if="!current" class="foot welcomeFoot">AI 生成内容仅供参考，班次与酒店均为模拟数据</div>
      </div>
    </main>
    <div v-if="modal" class="veil" @click.self="close">
      <section class="dialog" role="dialog" aria-modal="true" :aria-label="modal">
        <div class="dialogTitle">{{modal}}<button class="icon" aria-label="关闭" @click="close"><X/></button></div>
        <template v-if="modal==='搜索对话'">
          <label class="searchbox"><Search/><input v-model="search" placeholder="搜索问题或回复" /></label>
          <p v-if="!history.length" class="muted">{{search?'没有找到匹配的对话。':'当前浏览器还没有保存过对话。'}}</p>
          <template v-for="g in groups" :key="g">
            <small v-if="history.some(s=>getGroup(s.updated)===g)" class="group">{{g}}</small>
            <button v-for="s in history.filter(s=>getGroup(s.updated)===g)" :key="s.id" class="result" @click="jump(s.id)"><MessageSquare/>{{s.title}}<ChevronRight/></button>
          </template>
        </template>
        <template v-else-if="modal==='任务记录'">
          <p v-if="!taskList.length" class="muted">提交差旅需求后，可以在这里查看任务进度和结果。</p>
          <button v-for="{turn,chat} in taskList" :key="turn.id" class="result" @click="jump(chat,turn.id)">
            <ListChecks/><span>{{turn.text.slice(0,54)}}<small>{{new Date(turn.time).toLocaleString('zh-CN')}} · {{states[turn.state]}}</small></span><ChevronRight/>
          </button>
        </template>
        <template v-else-if="modal==='服务状态'">
          <div v-for="(key,i) in Object.keys(status)" :key="key" class="service"><i class="dot" :class="{on:status[key]}"></i>{{byKey[key]?.name || '主 Agent'}}<small>127.0.0.1:{{8000+i}}</small>{{status[key]?'在线':'未连接'}}</div>
          <button class="link" @click="refresh"><RefreshCw :class="{spin: checking}"/>重新检查</button>
        </template>
        <template v-else-if="modal==='个人偏好'">
          <p class="muted">偏好会保存在当前浏览器关联的用户标识下。选择示例并编辑，发送后由主 Agent 记住。</p>
          <button v-for="q in ['请记住，我出差时优先乘坐高铁二等座。','请记住，我偏好含早餐的双床房。','我设置过哪些差旅偏好？','请忘掉我的房型偏好。']" :key="q" class="result" @click="draft(q)"><Settings2/>{{q}}<ArrowUpRight/></button>
        </template>
        <template v-else>
          <h3>描述你的行程</h3><p>输入出发地、目的地、出行日期和职级。主 Agent 会按需协调酒店、交通和财务助手。</p>
          <h3>继续提问</h3><p>Enter 发送，Shift + Enter 换行。需要补充条件时，在同一对话中回复即可。新建对话会保留长期偏好。</p>
          <h3>本地体验</h3><p>当前使用模拟库存，日期覆盖 2026 年 9 月 29 日至 2027 年 6 月 26 日。仅支持查询，不会实际下单。请勿输入真实敏感信息。</p>
        </template>
      </section>
    </div>
    <button v-if="warning" class="toast" @click="warning=''">{{warning}}<X/></button>
  </div>
</template>
