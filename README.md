# TripFlow

TripFlow 是一个以企业差旅为场景的多智能体学习项目。主 Agent 识别用户意图、生成计划、按依赖关系调用 A2A 子 Agent。酒店、交通和财务子 Agent 提取查询条件，分别通过 MCP 调用参数化 SQL 工具。行程、员工、库存和价格均为模拟数据。

## 本地运行

1. 使用 Python 3.13 创建虚拟环境，执行 `python -m pip install -r requirements.txt`。将 `.env.example` 复制为 `.env`，填写模型和数据库连接信息。
2. 在 MySQL 8 上执行 [业务库脚本](database/schema.sql) 和 [记忆库脚本](database/memory.sql)。为各数据库分别设置账号和权限。若要生成模拟数据，用具有写入权限的账号在空表上执行 `python -m database.seed`。日常查询只需业务库读权限，记忆库需要 SELECT、INSERT 和 UPDATE。
3. 按[子 Agent 说明](sub_agents/README.md)启动 MCP 和子 Agent，再运行 `python -m main_agent`。接口见[主 Agent 说明](main_agent/README.md)。
4. 在 `frontend` 目录中使用 Node.js 22.12+ 或 24，执行 `npm ci` 和 `npm run dev`。访问 http://127.0.0.1:5173/ 。

## 测试

执行 `python -m unittest tests.test_units tests.test_main` 进行离线测试。联调测试需要实际数据库、子服务和模型额度，断言中的日期、金额与初始化批次有关。业务对话会调用外部大模型，请使用模拟信息。服务默认仅在本机开放。
