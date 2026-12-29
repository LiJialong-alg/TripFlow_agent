"""真实联调。运行前启动三个子 Agent 和三个 MCP 服务，会调用 DeepSeek 并只读查询服务器。"""

import asyncio
import unittest
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from config import Config


async def rpc(client, agent, method, params):
    """用主 Agent 将来使用的 A2A JSON-RPC 请求格式发消息，并检查响应关联标识。"""
    request_id = str(uuid4())
    response = await client.post(
        Config.QUERY_URLS[agent], headers={"A2A-Version": "1.0"},
        json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params},
    )
    response.raise_for_status()
    body = response.json()
    if body.get("jsonrpc") != "2.0" or body.get("id") != request_id or "error" in body:
        raise AssertionError(body)
    return body["result"]


async def send(client, agent, question, previous=None):
    """首次请求只传自然语言。追问携带原任务 ID 和上下文 ID。"""
    message = {"messageId": str(uuid4()), "role": "ROLE_USER", "parts": [{"text": question}]}
    if previous:
        message.update(taskId=previous["id"], contextId=previous["contextId"])
    result = await rpc(client, agent, "SendMessage", {"message": message})
    return result["task"]


class LiveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(timeout=100, trust_env=False)
        self.addAsyncCleanup(self.client.aclose)

    def completed(self, task):
        self.assertEqual(task["status"]["state"], "TASK_STATE_COMPLETED", task["status"])
        text = task["artifacts"][0]["parts"][0]["text"]
        self.assertRegex(text, "[一-龥]")
        self.assertNotIn("query_type", text)
        return text

    async def test_cards_and_tools(self):
        for agent, url in Config.QUERY_URLS.items():
            with self.subTest(agent=agent):
                card_url = httpx.URL(url).copy_with(path="/.well-known/agent-card.json")
                card = (await self.client.get(card_url)).json()
                api = card["supportedInterfaces"][0]
                self.assertEqual((api["url"], api["protocolBinding"], api["protocolVersion"]),
                                 (url, "JSONRPC", "1.0"))
                tool_name = f"query_{agent}"
                self.assertEqual(card["skills"][0]["id"], tool_name)
                endpoint = f"http://127.0.0.1:{Config.MCP_PORTS[agent]}/mcp"
                async with streamable_http_client(endpoint, http_client=self.client) as (reader, writer, _):
                    async with ClientSession(reader, writer) as session:
                        await session.initialize()
                        tools = (await session.list_tools()).tools
                        self.assertEqual([t.name for t in tools], [tool_name])
                        self.assertEqual(set(tools[0].inputSchema["properties"]), {"query_type", "params"})
                        self.assertEqual(set(tools[0].inputSchema["required"]), {"query_type", "params"})
                        # 旧版 MCP 的自然语言入口必须失效，不能再触发模型请求。
                        rejected = await session.call_tool(tool_name, {"question": "查询"})
                        self.assertTrue(rejected.isError)

    async def test_all_queries(self):
        # 固定初始化时的样例日期和工号，校验三个真实库中的已知价格、城市和状态。
        cases = [
            ("hotel", "上海虹桥站2公里内有停车场的酒店有哪些？", ["嘉禾庭院", "250 米", "有停车场"]),
            ("hotel", "2027年1月6日入住上海浦东新区，住两晚，每晚不超过500元的双床房",
             ["2027-01-08", "双床房", "507.00 元", "935.00 元"]),
            ("hotel", "查询出差单 TF2027010610001 的住宿订单", ["外滩", "815.00 元", "已预订"]),
            ("traffic", "查2027年1月6日上午武汉到上海的高铁二等座，不超过400元",
             ["G1001", "07:20", "上海虹桥站", "336.00 元"]),
            ("traffic", "查出差单 TF2027010610001 的往返票", ["去程", "CZ1004", "691.00 元", "返程", "G1053", "336.00 元"]),
            ("finance", "查工号10001的职级和部门", ["林知远", "P5", "研发部"]),
            ("finance", "P5员工去上海的差旅标准是多少？", ["500.00 元", "二等座", "经济舱", "180.00 元"]),
            ("finance", "查询研发部2027年差旅预算余额", ["研发部", "2027", "821147.00 元"]),
            ("finance", "查询出差单TF2027010610001的报销状态和费用明细",
             ["815.00 元", "1027.00 元", "540.00 元", "2382.00 元", "待出发"]),
            ("finance", "查询工号10001在2027年去上海的行程记录", ["TF2027010610001", "2027-01-06", "上海"]),
            ("finance", "工号10001在上海的住宿上限是多少？", ["P5", "500.00 元"]),
            ("traffic", "查出差单 TF2027010610001 的返程票", ["1 张票", "返程", "G1053"]),
            ("hotel", "查2099年1月6日入住上海，1月8日离店的空房", ["没有查到"]),
            ("traffic", "查2027年1月6日武汉到上海价格不超过1元的高铁", ["没有查到"]),
            ("finance", "工号999999的员工属于哪个部门？", ["没有查到"]),
        ]
        # 每批最多三条。不同任务并发执行，逐条检查结果，避免串单。
        seen = set()
        for start in range(0, len(cases), 3):
            batch = cases[start:start + 3]
            results = await asyncio.gather(*(send(self.client, a, q) for a, q, _ in batch),
                                           return_exceptions=True)
            for (agent, question, expected), result in zip(batch, results):
                with self.subTest(agent=agent, question=question):
                    if isinstance(result, Exception):
                        raise result
                    self.assertNotIn(result["id"], seen)
                    seen.add(result["id"])
                    text = self.completed(result)
                    for word in expected:
                        self.assertIn(word, text)

    async def test_follow_up(self):
        first = await send(self.client, "hotel", "查上海浦东新区每晚不超过500元的双床房")
        self.assertEqual(first["status"]["state"], "TASK_STATE_INPUT_REQUIRED")
        self.assertIn("入住", first["status"]["message"]["parts"][0]["text"])
        second = await send(self.client, "hotel", "2027年1月6日入住，住两晚", first)
        self.assertEqual((second["id"], second["contextId"]), (first["id"], first["contextId"]))
        text = self.completed(second)
        self.assertIn("浦东新区", text)
        self.assertIn("双床房", text)
        self.assertIn("3 个", text)
        # 已完成任务可以通过标准 GetTask 接口再次读取，不重复调用模型。
        saved = await rpc(self.client, "hotel", "GetTask", {"id": second["id"]})
        self.assertEqual(self.completed(saved), text)

    async def test_missing_input(self):
        for agent, question, expected in [
            ("traffic", "查武汉到上海的高铁二等座", "日期"),
            ("finance", "去上海的住宿报销上限是多少？", "职级"),
        ]:
            with self.subTest(agent=agent):
                task = await send(self.client, agent, question)
                self.assertEqual(task["status"]["state"], "TASK_STATE_INPUT_REQUIRED")
                self.assertIn(expected, task["status"]["message"]["parts"][0]["text"])
                self.assertFalse(task.get("artifacts"))
