"""本地 HTTP 入口。启动时注册子 Agent、初始化模型并加载 MySQL 记忆。"""

import asyncio
import logging
from contextlib import asynccontextmanager

import httpx
import pymysql
import uvicorn
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from config import Config
from .agent import MainAgent, response
from .clients import AgentError, LLM, Registry
from .memory import Memory


class ChatRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    user_id: str = Field(min_length=1, max_length=64)
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=4000)
    new_task: bool = False


@asynccontextmanager
async def lifespan(app):
    async with httpx.AsyncClient(timeout=100, trust_env=False) as local, httpx.AsyncClient(timeout=60) as remote:
        registry = Registry(local)
        await registry.register()
        llm = LLM(remote)
        memory = Memory()
        await asyncio.to_thread(memory.load)
        agent = MainAgent(llm, registry, memory)
        app.state.agent = agent
        logging.getLogger("uvicorn.error").info("已注册 %d 个子 Agent，已恢复 %d 个会话。",
                                                len(registry.cards), len(memory.sessions))
        # 只重启中断的只读计划。待补充任务继续等用户，已完成和失败的任务不会自动重跑。
        for (user, session), saved in list(memory.sessions.items()):
            if saved.task.get("state") == "running":
                await agent.chat(user, session, "", recover=True)
        yield


async def chat(request):
    try:
        body = ChatRequest.model_validate_json(await request.body())
    except ValidationError:
        return JSONResponse({"error": "请提供有效的 user_id、session_id 和非空 message。"}, status_code=400)
    try:
        result = await request.app.state.agent.chat(
            body.user_id, body.session_id, body.message, new_task=body.new_task,
        )
        return JSONResponse(result)
    except AgentError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    except pymysql.MySQLError:
        return JSONResponse({"error": "当前无法保存任务进度，请检查记忆库连接。"}, status_code=503)


async def latest_task(request):
    """服务重启后，旧 HTTP 连接已断开。原用户可按会话取回最新任务，无需重复查询。"""
    key = (request.query_params.get("user_id"), request.query_params.get("session_id"))
    memory = request.app.state.agent.memory.sessions.get(key)
    if not memory or not memory.task:
        return JSONResponse({"error": "未找到对应会话。"}, status_code=404)
    return JSONResponse(response(memory, memory.task.get("answer", "")))


app = Starlette(routes=[Route("/chat", chat, methods=["POST"]), Route("/task", latest_task)], lifespan=lifespan)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=Config.MAIN_PORT)
