# TripFlow 主 Agent

主 Agent 接收本机 HTTP 请求。它从三个子 Agent 的 Agent Card 读取业务能力，用 A2A 1.0 调用子 Agent。只有子 Agent 调用 MCP，只有 MCP 读取业务库。

## 启动

当前服务器已执行 [memory.sql](../database/memory.sql)，不需要重复建库。主 Agent 使用单独的记忆库账号，连接信息存放在项目根目录的 `.env`。

先启动 [三个 MCP 和三个子 Agent](../sub_agents/README.md)。在项目根目录另开一个 PowerShell 窗口运行以下命令。

```powershell
.\.venv\Scripts\python.exe -m main_agent
```

启动时会校验三个 Agent Card，初始化 DeepSeek 客户端，读取 MySQL 记忆并继续执行中断的任务。启动完成后监听 `127.0.0.1:8000`。当前实现使用单个主进程，避免多个主进程同时恢复同一任务。

## 发起对话

```powershell
$body = @{
    user_id = 'demo'
    session_id = 'shanghai'
    message = '我是P5，2027年1月6日从武汉去上海出差3天，按差旅标准安排往返高铁和浦东新区双床房，算出住宿加交通的总价，补贴单列。'
} | ConvertTo-Json
$result = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8000/chat' -ContentType 'application/json; charset=utf-8' -Body $body
$result.plan | Format-Table
$result.answer
```

返回字段包括任务编号 `task_id`、意图 `intent`、步骤 `plan`、状态 `state` 和中文回复 `answer`。

| 状态 | 如何继续 |
|---|---|
| `running` | 正在执行。可用下方地址查看最新进度。 |
| `input_required` | 使用相同的用户和会话标识，把缺少的条件作为下一条消息发送。 |
| `failed` | 发送“重试”或“继续”，从未完成的步骤开始。 |
| `completed` | 可直接询问“刚才哪家最便宜”，或提出新的差旅问题。 |

重启会断开旧的 HTTP 连接，客户端可用以下命令读取该会话最近一次任务。

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/task?user_id=demo&session_id=shanghai'
```

在等待补充条件时，如需另起任务，在请求中添加 `"new_task": true`。换用新的 `session_id` 可以开始独立对话，同一用户仍共享偏好。例如在一个会话说“请记住，以后我住酒店都偏好双床房”，另一个会话查询房型时会考虑该偏好。

## 代码阅读顺序

1. [入口](./__main__.py) 注册服务、加载记忆和接收消息。
2. [规划](./planning.py) 先匹配明确的单项意图，其他请求由模型结合记忆制定有序计划。步骤从 1 编号，只允许引用前序步骤。
3. [执行](./agent.py) 按计划逐步读取依赖结果、确定查询、调用子 Agent、观察并记录结果。缺少条件会中断计划，全部完成后才汇总。
4. [通信](./clients.py) 负责 DeepSeek 调用、Agent Card 校验和 A2A 消息。子 Agent 的首个结果部分是中文，第二部分包含结构化数据。
5. [记忆](./memory.py) 保存最近 12 条对话、用户偏好、当前任务和全部子查询记录。每个会话恢复最近 10 条查询记录参与规划。

任务恢复以最后一次成功写入 MySQL 的步骤为准。已完成步骤跳过，停止时正在执行的只读查询可能再次发送。模拟库存覆盖 2026-09-29 到 2027-06-26。复杂任务的最终总结由模型生成，实际付款前应核对金额。系统仅查询，无预订和支付操作。

本机接口按调用方提供的用户和会话标识读取记忆，没有身份认证。规划及汇总会向 DeepSeek 发送相关偏好、近期对话和业务查询结果。请使用模拟数据。

## 测试

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_main tests.test_units
.\.venv\Scripts\python.exe -m unittest -v tests.test_main_live
```

第一条命令离线运行。第二条命令通过真实服务和 MySQL 验证重启恢复，会调用模型，写入以 `qa_recovery_` 开头的独立测试会话，不修改业务记录。
