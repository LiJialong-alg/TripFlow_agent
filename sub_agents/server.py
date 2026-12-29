"""三个子 Agent 共用的 A2A 入口。每个进程只注册一个业务和对应的中文回复函数。"""

import logging
from urllib.parse import urlsplit

import uvicorn
from a2a.helpers import get_message_text, new_data_part, new_task, new_text_part
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill, Role, TaskState
from starlette.applications import Starlette

from config import Config
from .query import NeedInput, ServiceError, run_query


def question_from(context: RequestContext) -> str:
    """仅合并同一个任务的用户消息。补充日期时保留上次的城市和预算。"""
    parts = []
    if context.current_task:
        for message in context.current_task.history:
            if message.role == Role.ROLE_USER and message.message_id != context.message.message_id:
                parts.append(get_message_text(message))
    latest = context.get_user_input().strip()
    if not latest:
        raise NeedInput("请提供需要查询的文字内容。")
    return "\n".join([*parts, latest])


class QueryExecutor(AgentExecutor):
    def __init__(self, agent, render):
        self.agent = agent
        self.render = render

    async def execute(self, context: RequestContext, event_queue):
        """接收 SendMessage。新任务先提交，已有任务收到补充条件后继续执行。"""
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        if not context.current_task:
            await event_queue.enqueue_event(new_task(
                context.task_id, context.context_id, TaskState.TASK_STATE_SUBMITTED,
                history=[context.message],
            ))
        await updater.start_work()
        try:
            data = await run_query(self.agent, question_from(context))
            answer = self.render(data)
        except NeedInput as exc:
            await updater.requires_input(updater.new_agent_message([new_text_part(str(exc))]))
            return
        except ServiceError as exc:
            await updater.failed(updater.new_agent_message([new_text_part(str(exc))]))
            return
        except Exception as exc:
            # 不把内部异常、提示词或连接参数发给主 Agent。
            logging.error("%s 查询异常 %s", self.agent, type(exc).__name__)
            await updater.failed(updater.new_agent_message([new_text_part("查询处理失败，请稍后重试。")]))
            return
        # 中文回复放在任务产物里，主 Agent 读取 task.artifacts[0].parts[0].text。
        # 保留原中文回复位置，附带结构化数据供主 Agent 引用，避免从中文段落猜测金额。
        await updater.add_artifact([new_text_part(answer), new_data_part(data)], name="查询结果")
        await updater.complete()

    async def cancel(self, context: RequestContext, event_queue):
        await TaskUpdater(event_queue, context.task_id, context.context_id).cancel()


def serve(agent: str, name: str, description: str, render):
    """用官方 SDK 提供 Agent Card 和 A2A 1.0 JSON-RPC 接口。"""
    url = Config.QUERY_URLS[agent]
    address = urlsplit(url)
    card = AgentCard(
        name=name, description=description, version="1.0.0",
        supported_interfaces=[AgentInterface(url=url, protocol_binding="JSONRPC", protocol_version="1.0")],
        capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"], default_output_modes=["text/plain", "application/json"],
        skills=[AgentSkill(id=f"query_{agent}", name=name, description=description, tags=[agent])],
    )
    handler = DefaultRequestHandler(
        agent_executor=QueryExecutor(agent, render), task_store=InMemoryTaskStore(), agent_card=card,
    )
    routes = create_agent_card_routes(card) + create_jsonrpc_routes(handler, rpc_url=address.path)
    uvicorn.run(Starlette(routes=routes), host=address.hostname, port=address.port)
