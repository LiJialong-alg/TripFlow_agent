"""主 Agent 执行循环，保存可恢复的计划、动作和观察结果。"""

import asyncio
from uuid import uuid4

from .clients import AgentError
from .planning import make_plan, next_action, summarize


def response(memory, answer):
    """只公开步骤目标、依赖和状态，不展示提示词或模型内部推理。"""
    task = memory.task
    return {
        "task_id": task["id"], "state": task["state"], "intent": task["intent"],
        "plan": [{"step": n, **{k: s[k] for k in ("agent", "goal", "depends_on", "state")}}
                 for n, s in enumerate(task["steps"], 1)],
        "answer": answer,
    }


class MainAgent:
    def __init__(self, llm, registry, memory):
        self.llm = llm
        self.registry = registry
        self.memory = memory

    async def chat(self, user, session, message, *, recover=False, new_task=False):
        async with self.memory.locks[user]:
            memory, prefs = self.memory.snapshot(user, session)
            old = memory.task
            if recover and old.get("state") != "running":
                return
            waiting = old.get("state") == "input_required" and not new_task
            retry = old.get("state") == "failed" and message in ("继续", "重试") and not new_task
            if recover or retry:
                old["state"] = "running"
                old.pop("answer", None)
                if retry:
                    memory.say("user", message)
            elif waiting:
                memory.say("user", message)
                # 只继续被中断的步骤。已完成的依赖结果仍在内存和 MySQL 中。
                step = next(s for s in old["steps"] if s["state"] == "input_required")
                old["question"] += "\n补充条件：" + message
                step["goal"] += "\n补充条件：" + message
                if step.get("ref"):
                    step["sent"] += "\n补充条件：" + message
                old["state"] = "running"
                old.pop("answer", None)
                step["state"] = "pending"
            else:
                plan = await make_plan(self.llm, self.registry.cards, message, memory, prefs)
                for key, value in plan.preferences.items():
                    if value is None:
                        prefs.pop(key, None)
                    else:
                        prefs[key] = value
                memory.say("user", message)
                memory.task = {
                    "id": uuid4().hex, "intent": plan.intent, "question": message, "state": "running",
                    "steps": [dict(step.model_dump(), state="pending") for step in plan.steps],
                }
                if not plan.steps:
                    return await self.finish(user, session, memory, prefs, "completed", plan.reply)

            await self.memory.save(user, session, memory, prefs)
            return await self.execute(user, session, memory, prefs)

    async def finish(self, user, session, memory, prefs, state, answer, event=None):
        memory.task.update(state=state, answer=answer)
        memory.say("assistant", answer)
        await self.memory.save(user, session, memory, prefs, event)
        return response(memory, answer)

    async def execute(self, user, session, memory, prefs):
        task = memory.task
        for number, step in enumerate(task["steps"], 1):
            if step["state"] == "completed":
                continue
            # ReAct 的决策阶段。未完成的依赖不能被跳过，已生成的查询在重启时直接复用。
            if "sent" not in step:
                try:
                    action, text = await next_action(self.llm, task, step)
                except AgentError as exc:
                    step["state"] = "failed"
                    return await self.finish(user, session, memory, prefs, "failed", str(exc))
                if action == "ask":
                    step["state"] = "input_required"
                    return await self.finish(user, session, memory, prefs, "input_required", text)
                step["sent"] = text

            # 执行阶段。先持久化将要发送的动作，再发 A2A 请求。
            step["state"] = "running"
            await self.memory.save(user, session, memory, prefs)
            try:
                result = await self.registry.call(step["agent"], step["sent"], step.get("ref"))
                # 子 Agent 的提取阶段偶尔未收到模型结果，此时尚未查询数据库。
                # 仅重试这一类失败，不自动重复用户追问、无匹配结果或数据库报错。
                if result["state"] == "failed" and result["answer"].startswith("暂时无法提取查询条件"):
                    await self.memory.save(user, session, memory, prefs, dict(
                        step=number, agent=step["agent"], question=step["sent"],
                        state="failed", answer=result["answer"],
                    ))
                    await asyncio.sleep(1)
                    result = await self.registry.call(step["agent"], step["sent"])
            except AgentError as exc:
                result = {"state": "failed", "answer": str(exc)}

            # 观察阶段。子任务返回缺少条件或失败时，暂停整个计划，避免生成虚假结论。
            step.update(result)
            event = dict(step=number, agent=step["agent"], question=step["sent"],
                         state=step["state"], answer=step["answer"])
            if step["state"] != "completed":
                if step["state"] == "failed":
                    step.pop("ref", None)  # 已终止的 A2A 任务不可继续，重试时发起新查询。
                return await self.finish(user, session, memory, prefs, step["state"], step["answer"], event)
            await self.memory.save(user, session, memory, prefs, event)

        # 汇总失败时保留前面所有查询结果。用户发“重试”只重做汇总。
        try:
            answer = await summarize(self.llm, task)
        except AgentError as exc:
            return await self.finish(user, session, memory, prefs, "failed", str(exc))
        return await self.finish(user, session, memory, prefs, "completed", answer)
