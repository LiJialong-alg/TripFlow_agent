"""主 Agent 离线测试。用固定的模型决策和工具结果验证执行顺序与状态转换。"""

import unittest
from unittest.mock import AsyncMock

from pydantic import ValidationError

from main_agent.agent import MainAgent
from main_agent.memory import Memory, Session
from main_agent.planning import Plan, route


class RoutingTests(unittest.TestCase):
    def test_quick_route(self):
        for text, expected in [("查询上海酒店", "hotel"), ("武汉去上海的高铁", "traffic"),
                               ("查询P5上海差旅标准", "finance"), ("查工号10001的职级", "finance")]:
            self.assertEqual(route(text).steps[0].agent, expected)

    def test_complex_route(self):
        for text in ["安排往返高铁", "按差旅标准查酒店", "我喜欢双床房", "刚才酒店多少钱？"]:
            self.assertIsNone(route(text))

    def test_invalid_dependencies(self):
        for key in (0, 1, 2, -1):
            with self.assertRaises(ValidationError):
                Plan(intent="查询", steps=[dict(agent="hotel", goal="查酒店", depends_on=[key])])

    def test_conversation_window(self):
        memory = Session()
        for i in range(18):
            memory.say("user", str(i))
        self.assertEqual(len(memory.messages), 12)
        self.assertEqual(memory.messages[0]["text"], "6")


class ExecutionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.mem = Memory()
        self.mem._write = lambda *args: None  # 仅跳过数据库 I/O，仍执行内存窗口更新。
        self.registry = AsyncMock()
        self.registry.cards = {"finance": "财务", "hotel": "酒店"}
        self.llm = AsyncMock()
        self.agent = MainAgent(self.llm, self.registry, self.mem)
        self.plan = {"intent": "依标查房", "steps": [
            {"agent": "finance", "goal": "查询P5上海标准"},
            {"agent": "hotel", "goal": "按上限查上海酒店", "depends_on": [1]},
        ]}
        self.policy = {"state": "completed", "answer": "每晚500元",
                       "data": {"params": {}, "rows": [{"hotel_limit": "500"}]}}

    async def test_plan_observe_and_finish(self):
        self.llm.ask.side_effect = [self.plan, {"action": "query", "text": "上海每晚500元以内的酒店"},
                                    {"answer": "推荐双床房"}]
        self.registry.call.side_effect = [self.policy, {"state": "completed", "answer": "双床房"}]
        result = await self.agent.chat("u", "s", "按差旅标准安排住宿")
        self.assertEqual(result["answer"], "推荐双床房")
        self.assertEqual(self.llm.ask.await_args_list[1].args[1]["已完成步骤"][0]["结果"][0]["hotel_limit"], "500")
        self.assertEqual(self.registry.call.await_args.args[1], "上海每晚500元以内的酒店")
        self.assertEqual(len(self.mem.sessions["u", "s"].history), 2)

    async def test_ask_before_dependent_step(self):
        self.llm.ask.side_effect = [self.plan, {"action": "ask", "text": "请提供日期"}]
        self.registry.call.return_value = self.policy
        result = await self.agent.chat("u", "s", "按差旅标准安排住宿")
        self.assertEqual(result["state"], "input_required")
        self.assertEqual(self.registry.call.await_count, 1)

    async def test_retry_keeps_previous_result(self):
        self.llm.ask.side_effect = [self.plan, {"action": "query", "text": "查上海的酒店"}, {"answer": "已查到"}]
        self.registry.call.side_effect = [self.policy, {"state": "failed", "answer": "工具离线"},
                                          {"state": "completed", "answer": "双床房"}]
        first = await self.agent.chat("u", "s", "按差旅标准安排住宿")
        self.assertEqual(first["state"], "failed")
        second = await self.agent.chat("u", "s", "重试")
        self.assertEqual(first["task_id"], second["task_id"])
        self.assertEqual(second["state"], "completed")
        self.assertEqual([call.args[0] for call in self.registry.call.await_args_list], ["finance", "hotel", "hotel"])

    async def test_resume_user_input(self):
        ref = {"id": "a", "contextId": "b"}
        self.registry.call.side_effect = [{"state": "input_required", "ref": ref, "answer": "哪天入住？"},
                                          {"state": "completed", "answer": "查到两家"}]
        first = await self.agent.chat("u", "s", "上海查空房")
        second = await self.agent.chat("u", "s", "明天住一晚")
        self.assertEqual(first["task_id"], second["task_id"])
        self.assertEqual(self.registry.call.await_args.args[2], ref)
        self.assertIn("明天", self.registry.call.await_args.args[1])

    async def test_preferences_are_user_scoped(self):
        self.llm.ask.side_effect = [{"intent": "偏好", "preferences": {"房型": "双床"}, "reply": "记住了"},
                                    {"intent": "偏好", "preferences": {"房型": None}, "reply": "已清除"}]
        await self.agent.chat("u", "1", "记住我偏好双床房")
        self.assertEqual(self.mem.snapshot("u", "2")[1]["房型"], "双床")
        self.assertFalse(self.mem.snapshot("other", "1")[1])
        await self.agent.chat("u", "2", "忘掉房型偏好")
        self.assertFalse(self.mem.snapshot("u", "1")[1])
