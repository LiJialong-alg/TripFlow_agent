"""离线测试参数校验、实体提取边界、任务状态和回复格式，不写入任何业务数据。"""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from a2a.helpers import new_text_message
from a2a.types import Role, TaskState

from config import Config
from mcp_servers import finance, hotel, traffic
from mcp_servers.common import validate
from sub_agents import query
from sub_agents.finance import render as finance_reply
from sub_agents.hotel import render as hotel_reply
from sub_agents.server import QueryExecutor, question_from
from sub_agents.traffic import render as traffic_reply


class QueryTests(unittest.TestCase):
    def test_structured_reply(self):
        expected = {"query_type": "policy", "params": {"city": "上海", "job_level": "P5"}}
        self.assertEqual(query.parse_arguments(json.dumps(expected)), expected)

    def test_bad_model_json(self):
        for raw in ["", "[]", "null", "{}", '{"query_type":"rooms","params":[]}',
                    '{"query_type":"rooms","params":{},"tool":"other"}']:
            with self.subTest(raw=raw), self.assertRaises(query.ServiceError):
                query.parse_arguments(raw)

    def test_clarification(self):
        with self.assertRaisesRegex(query.NeedInput, "出发日期"):
            query.parse_arguments('{"clarification":"请补充出发日期。"}')

    def test_invalid_conditions(self):
        # 在执行固定 SQL 之前拦截错误，既不连接数据库也不消耗模型调用。
        route = {"origin": "武汉", "destination": "上海", "departure_date": "2027-01-06"}
        for module, kind, params in [
            (hotel, "rooms", {"city": "上海"}),
            (hotel, "rooms", {"city": "上海", "check_in": "2027-01-08", "check_out": "2027-01-08"}),
            (hotel, "rooms", {"city": "上海", "check_in": "2027-02-30", "check_out": "2027-03-04"}),
            (hotel, "hotels", {"city": "上海", "min_stars": 6}),
            (hotel, "hotels", {"city": "上海", "max_distance_m": 200}),
            (hotel, "order", {"trip_no": "TF1"}),
            (traffic, "schedules", dict(route, destination="武汉")),
            (traffic, "schedules", dict(route, max_price=-1)),
            (traffic, "schedules", dict(route, earliest="18:00", before="09:00")),
            (traffic, "schedules", dict(route, earliest="25:00")),
            (traffic, "schedules", dict(route, transport_type="飞机", seat_class="二等座")),
            (finance, "policy", {"city": "上海"}),
            (finance, "policy", {"city": "上海", "job_level": "P10"}),
            (finance, "employee", {"employee_id": True}),
            (finance, "budget", {"department": "研发部", "year": 2027, "extra": "x"}),
        ]:
            with self.subTest(kind=kind, params=params), self.assertRaises(ValueError):
                values = validate(module.QUERIES[kind], params, module.FIELDS)
                module.check(values)

    def test_empty_rows(self):
        for render, kind in [(hotel_reply, "rooms"), (traffic_reply, "tickets"), (finance_reply, "trips")]:
            with self.subTest(kind=kind):
                text = render({"query_type": kind, "params": {}, "rows": []})
                self.assertIn("没有查到", text)

    def test_database_failure(self):
        error = SimpleNamespace(isError=True, content=[SimpleNamespace(text="数据库查询失败，请检查该业务的连接配置及服务状态。")])
        with self.assertRaisesRegex(query.ServiceError, "数据库"):
            query.read_result(error)

    def test_empty_tool_reply(self):
        with self.assertRaises(query.ServiceError):
            query.read_result(SimpleNamespace(isError=False, structuredContent=None))

    def test_task_history(self):
        original = new_text_message("查上海酒店", role=Role.ROLE_USER)
        current = new_text_message("住两晚", role=Role.ROLE_USER)
        context = SimpleNamespace(message=current, get_user_input=lambda: "住两晚",
                                  current_task=SimpleNamespace(history=[original, new_text_message("请补充"), current]))
        self.assertEqual(question_from(context), "查上海酒店\n住两晚")


class AsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_without_model_key(self):
        with patch.object(Config, "DEEPSEEK_API_KEY", ""), self.assertRaises(query.ServiceError):
            await query.extract("酒店", "说明")

    async def test_model_timeout(self):
        with patch.object(Config, "DEEPSEEK_API_KEY", "test"), patch.object(
            httpx.AsyncClient, "post", side_effect=httpx.ReadTimeout("timeout")
        ), self.assertRaisesRegex(query.ServiceError, "无法提取"):
            await query.extract("高铁", "说明")

    async def test_failed_task(self):
        message = new_text_message("查酒店", role=Role.ROLE_USER)
        context = SimpleNamespace(task_id="task", context_id="context", current_task=None,
                                  message=message, get_user_input=lambda: "查酒店")
        queue = AsyncMock()
        with patch("sub_agents.server.run_query", side_effect=query.ServiceError("工具连接失败")):
            await QueryExecutor("hotel", hotel_reply).execute(context, queue)
        event = queue.enqueue_event.await_args.args[0]
        self.assertEqual(event.status.state, TaskState.TASK_STATE_FAILED)
        self.assertEqual(event.status.message.parts[0].text, "工具连接失败")

    async def test_cancel_task(self):
        queue = AsyncMock()
        await QueryExecutor("finance", finance_reply).cancel(
            SimpleNamespace(task_id="task", context_id="context"), queue)
        self.assertEqual(queue.enqueue_event.await_args.args[0].status.state, TaskState.TASK_STATE_CANCELED)

    async def test_blank_question(self):
        with self.assertRaises(query.NeedInput):
            await query.run_query("traffic", "  ")
