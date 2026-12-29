# TripFlow 子 Agent

酒店、交通、财务各运行一个 Python 进程。主 Agent 用 A2A 1.0 的 JSON-RPC 接口发送中文任务。
子 Agent 读取对应 MCP 工具的说明，调用 DeepSeek 提取查询类型和参数，再通过 MCP 查询服务器上的 MySQL。
数据库返回的金额、日期和班次由 Python 模板直接组织成中文，不再发送给模型。

## 本机启动

在项目根目录运行。当前项目已经创建了 `.venv`，新环境才需要执行以下安装命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

保留项目根目录的 `.env`。每行命令在一个独立终端运行，已运行的服务无需重复启动。

```powershell
.\.venv\Scripts\python.exe -m mcp_servers.hotel
.\.venv\Scripts\python.exe -m mcp_servers.traffic
.\.venv\Scripts\python.exe -m mcp_servers.finance
.\.venv\Scripts\python.exe -m sub_agents.hotel
.\.venv\Scripts\python.exe -m sub_agents.traffic
.\.venv\Scripts\python.exe -m sub_agents.finance
```

| 业务 | Agent Card 地址 | A2A 请求地址 | MCP 工具 |
|---|---|---|---|
| 酒店 | http://127.0.0.1:8001/.well-known/agent-card.json | http://127.0.0.1:8001/query | query_hotel |
| 交通 | http://127.0.0.1:8002/.well-known/agent-card.json | http://127.0.0.1:8002/query | query_traffic |
| 财务 | http://127.0.0.1:8003/.well-known/agent-card.json | http://127.0.0.1:8003/query | query_finance |

## 主 Agent 调用示例

用 GET 读取 Agent Card。将下列 JSON 通过 POST 发到财务服务的 `/query`，请求头包含
`Content-Type: application/json` 和 `A2A-Version: 1.0`。每次发送新消息都生成新的 `messageId`。

```json
{
  "jsonrpc": "2.0",
  "id": "1",
  "method": "SendMessage",
  "params": {
    "message": {
      "messageId": "7b363204-50f1-46fe-a136-87f592083153",
      "role": "ROLE_USER",
      "parts": [{"text": "P5 员工去上海的住宿上限和每日补贴是多少？"}]
    }
  }
}
```

读取 `result.task.status.state` 后按以下方式处理。

| 状态 | 主 Agent 处理方式 |
|---|---|
| `TASK_STATE_COMPLETED` | 读取 `result.task.artifacts[0].parts[0].text`。没有匹配的记录也会返回中文说明。 |
| `TASK_STATE_INPUT_REQUIRED` | 读取 `result.task.status.message.parts[0].text`，追问用户。将原任务的 `id`、`contextId` 分别填入下一次 `params.message.taskId`、`params.message.contextId`，发送补充条件。 |
| `TASK_STATE_FAILED` | 读取状态消息中的故障提示，稍后重新发起任务。 |

每次任务处理一个业务查询。主 Agent 可把同一个出差单号分别交给三个子 Agent。
使用 `GetTask` 和 `{"id":"任务ID"}` 作为请求参数可以回读任务。任务仅保存在对应进程内存中，重启后失效。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_units
.\.venv\Scripts\python.exe -m unittest -v tests.test_live
```

离线用例检查模型返回格式、参数约束、故障及任务状态，不访问外部服务。
真实联调用例要求六个服务都已启动，使用真实 DeepSeek API 和已初始化的三个服务器数据库。
一次完整联调通常会发起 19 次模型请求，消耗 API 额度。断言采用初始化时的模拟数据，
例如出差单 `TF2027010610001`，如业务数据已改变，需要同步核对预期值。测试只查询数据。
