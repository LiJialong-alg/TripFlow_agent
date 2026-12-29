# TripFlow MCP 查询服务

在项目根目录用 Python 3.13 执行 `python -m pip install -r requirements.txt`。保留本机的
`.env`，在三个终端分别运行下表命令。服务仅监听本机，使用 MCP Streamable HTTP。

| 启动命令 | MCP 客户端地址 | 工具 | 查询类型 |
|---|---|---|---|
| `python -m mcp_servers.hotel` | `http://127.0.0.1:8101/mcp` | `query_hotel` | `hotels`、`rooms`、`order` |
| `python -m mcp_servers.traffic` | `http://127.0.0.1:8102/mcp` | `query_traffic` | `schedules`、`tickets` |
| `python -m mcp_servers.finance` | `http://127.0.0.1:8103/mcp` | `query_finance` | `policy`、`employee`、`budget`、`trip`、`trips` |

## 调用示例

通过 MCP 客户端的 `tools/call` 调用。以下 JSON 是工具的 `arguments`。可用参数见
`tools/list` 返回的工具说明。一次调用只处理一个查询，往返班次要分别查询。

自然语言由 [子 Agent](../sub_agents/README.md) 解析。以下是直接传给 `query_hotel` 的参数。

```json
{"query_type":"rooms","params":{"city":"上海","district":"浦东新区","check_in":"2027-01-06","check_out":"2027-01-08","max_price":500,"room_type":"双床"}}
```

`query_traffic` 的出发时间包含下限，不包含上限。

```json
{"query_type":"schedules","params":{"origin":"武汉","destination":"上海","departure_date":"2027-01-06","transport_type":"高铁","seat_class":"二等座","before":"12:00"}}
```

`query_finance` 查询差旅标准时，可将职级换为员工工号 `"employee_id":10001`。

```json
{"query_type":"policy","params":{"city":"上海","job_level":"P5"}}
```

结果的 `structuredContent` 包含 `query_type`、`params`、`count` 和 `rows`。
金额用十进制字符串返回。列表最多返回 50 条，`count` 是本次返回条数。
缺参数或条件冲突会返回 MCP 工具错误，无匹配记录则返回空列表。模拟库存日期从
2026-09-29 到 2027-06-26，历史日期对应初始化时的快照。

## 复用现有模板

例如只查员工某一年的行程，可在 `finance.py` 的 `QUERIES` 中增加一项，重启财务服务。

```python
"annual_trips": Query("按工号和年份查年度行程", TRIPS, ("employee_id", "year"), ("city", "status")),
```

第三个参数是必填字段，第四个是可选字段。字段必须在 `FIELDS` 中有定义且被 SQL 使用。
只有支持空值跳过的筛选条件才能省略。新增组合会自动进入模型提示词和工具说明。
新增表关联、聚合方式或模板不支持的条件，需要在代码中补充固定 SQL。
