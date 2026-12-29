"""真实恢复测试。复用正式启动流程，在独立测试会话中模拟步骤间进程退出。"""

import asyncio
import unittest
from uuid import uuid4
from unittest.mock import patch

from main_agent.__main__ import app, lifespan
from main_agent.memory import Memory


class RecoveryTest(unittest.IsolatedAsyncioTestCase):
    async def test_reload_and_continue(self):
        """第一步真实查询后保存检查点。第二次启动从 MySQL 恢复并自动完成酒店步骤。"""
        user = "qa_recovery_" + uuid4().hex[:10]
        key = (user, "test")
        # 使用真实数据库，但测试启动时不接管其他用户正在运行的任务。
        class TestMemory(Memory):
            def load(self):
                super().load()
                self.sessions = {key: self.sessions[key]} if key in self.sessions else {}
                self.preferences = {user: self.preferences.get(user, {})}

        self.enterContext(patch("main_agent.__main__.Memory", TestMemory))
        async with lifespan(app):
            agent = app.state.agent
            result = await agent.chat(*key, "P5员工在上海的住宿上限是多少？")
            self.assertEqual(result["state"], "completed", result)
            memory, _ = agent.memory.snapshot(*key)
            first = memory.task["steps"][0]
            self.assertEqual(first["data"]["rows"][0]["hotel_limit"], "500.00")
            memory.task["state"] = "running"
            memory.task.pop("answer")
            memory.task["question"] = "按P5上海标准查2027年1月6日入住两晚的浦东新区双床房。"
            memory.task["steps"].append({
                "agent": "hotel", "goal": "按住宿限额查询上海浦东新区2027年1月6日至8日的双床房",
                "depends_on": [1], "state": "pending",
            })
            await agent.memory.save(*key, memory, {"房型": "双床房"})

        async with lifespan(app):
            restored = app.state.agent.memory
            self.assertIsNot(restored, agent.memory)
            mem, prefs = restored.snapshot(*key)
            self.assertEqual(prefs, {"房型": "双床房"})
            self.assertEqual(restored.snapshot(user, "other")[1], prefs)
            self.assertFalse(restored.snapshot(user, "other")[0].messages)
            self.assertFalse(restored.snapshot(user + "_other", "test")[1])
            self.assertEqual(mem.task["state"], "completed", mem.task.get("answer"))
            self.assertEqual(mem.task["steps"][0]["ref"], first["ref"])
            self.assertEqual(float(mem.task["steps"][1]["data"]["params"]["max_price"]), 500)
            self.assertIn("双床", mem.messages[-1]["text"])
            self.assertEqual(sum(e["agent"] == "finance" and e["state"] == "completed" for e in mem.history), 1)
            self.assertEqual(mem.history[-1]["agent"], "hotel")

        # 从磁盘再次读取，确认最后一步和汇总结果也已落库。
        disk = Memory()
        await asyncio.to_thread(disk.load)
        self.assertEqual(disk.sessions[key].task, mem.task)
