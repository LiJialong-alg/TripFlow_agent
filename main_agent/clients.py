"""主 Agent 的两个外部接口。LLM 负责规划和汇总，业务查询只走 A2A。"""

import asyncio
import json
from uuid import uuid4

import httpx

from config import Config


class AgentError(Exception):
    """可向用户展示的服务错误，不含外部响应正文和连接凭据。"""


class LLM:
    def __init__(self, client):
        if not Config.DEEPSEEK_API_KEY:
            raise AgentError("请配置主 Agent 所需的模型密钥。")
        self.client = client

    async def ask(self, instruction, payload):
        """与业务子 Agent 使用同一模型配置。只接收 JSON 决策或最终回复。"""
        # 联调中发现模型偶有连接中断或空回复。只重试一次，避免重新执行已完成的业务查询。
        for attempt in range(2):
            try:
                return await self._request(instruction, payload)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code < 500 and exc.response.status_code not in (408, 429):
                    break
            except (httpx.TransportError, KeyError, TypeError, ValueError, IndexError):
                pass
            if not attempt:
                await asyncio.sleep(1)
        raise AgentError("主 Agent 暂时无法获取有效的模型回复。")

    async def _request(self, instruction, payload):
        response = await self.client.post(
            Config.DEEPSEEK_BASE_URL.rstrip("/") + "/chat/completions",
            headers={"Authorization": "Bearer " + Config.DEEPSEEK_API_KEY},
            json={
                "model": Config.DEEPSEEK_MODEL, "temperature": 0,
                "thinking": {"type": "disabled"}, "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": instruction},
                    {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                ],
            },
        )
        response.raise_for_status()
        data = json.loads(response.json()["choices"][0]["message"]["content"])
        if not isinstance(data, dict):
            raise ValueError
        return data


class Registry:
    def __init__(self, client):
        self.client = client
        self.cards = {}

    async def register(self):
        """发现并核对三个 Agent Card，调用地址始终以本地配置为准。"""
        async def discover(name, url):
            response = await self.client.get(httpx.URL(url).copy_with(path="/.well-known/agent-card.json"))
            response.raise_for_status()
            card = response.json()
            compatible = any(i.get("url") == url and i.get("protocolBinding") == "JSONRPC"
                             and i.get("protocolVersion") == "1.0" for i in card["supportedInterfaces"])
            if not compatible or not any(s["id"] == f"query_{name}" for s in card["skills"]):
                raise AgentError(f"{name} 的 A2A 能力与配置不匹配。")
            self.cards[name] = card["description"]

        await asyncio.gather(*(discover(name, url) for name, url in Config.QUERY_URLS.items()))

    async def call(self, agent, question, previous=None):
        """发送一次查询，追问时续用原子任务。子进程重启丢失任务时，用完整问题重建。"""
        if agent not in self.cards:
            raise AgentError("该业务尚未注册。")
        message = {"messageId": uuid4().hex, "role": "ROLE_USER", "parts": [{"text": question}]}
        if previous:
            message.update(taskId=previous["id"], contextId=previous["contextId"])
        request_id = uuid4().hex
        try:
            response = await self.client.post(
                Config.QUERY_URLS[agent], headers={"A2A-Version": "1.0"},
                json={"jsonrpc": "2.0", "id": request_id, "method": "SendMessage", "params": {"message": message}},
            )
            response.raise_for_status()
            body = response.json()
            if body["id"] != request_id or body["jsonrpc"] != "2.0":
                raise ValueError
            if previous and body.get("error", {}).get("code") == -32001:
                return await self.call(agent, question)
            task = body["result"]["task"]
            status = task["status"]
            state = status["state"]
            ref = {"id": task["id"], "contextId": task["contextId"]}
            if state == "TASK_STATE_COMPLETED":
                parts = task["artifacts"][0]["parts"]
                data = parts[1]["data"]
                if not isinstance(data["rows"], list):
                    raise ValueError
                return dict(ref=ref, state="completed", answer=parts[0]["text"], data=data)
            text = status["message"]["parts"][0]["text"]
            return dict(ref=ref, state="input_required" if state == "TASK_STATE_INPUT_REQUIRED" else "failed",
                        answer=text)
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            raise AgentError("子 Agent 没有返回有效结果，请稍后重试。") from None
