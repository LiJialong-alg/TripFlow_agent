"""Planning 生成有序计划。ReAct 执行时只依据已完成步骤的观察结果决定后续动作。"""

import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from config import Config
from .clients import AgentError


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent: Literal["hotel", "traffic", "finance"]
    goal: str = Field(min_length=1)
    depends_on: list[int] = Field(default_factory=list)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: str = Field(min_length=1)
    steps: list[Step] = Field(default_factory=list, max_length=10)
    preferences: dict[str, str | None] = Field(default_factory=dict)
    reply: str = ""

    @model_validator(mode="after")
    def check_dependencies(self):
        # 只引用序号更小的步骤，从结构上排除循环、越界和自引用。
        for number, step in enumerate(self.steps, 1):
            if any(index < 1 or index >= number for index in step.depends_on):
                raise ValueError("依赖必须指向先前步骤")
        if not self.steps and not self.reply.strip():
            raise ValueError("没有可执行计划，也没有回复")
        return self


def route(question):
    """启发式路由只处理明确的单项查询。跨业务、引用前文和持久偏好交由模型规划。"""
    rules = {
        "查询酒店": r"酒店|宾馆|空房|房型|双床|大床|入住|退房",
        "查询交通": r"高铁|机票|航班|飞机|车票|余票|列车|二等座|经济舱|火车",
        "查询员工信息": r"职级|工号|所属部门",
        "查询差旅标准": r"差旅标准|报销标准|补贴|餐补|住宿上限|住宿限额|部门预算",
        "核算差旅费用": r"报销状态|费用明细|差旅费用|差旅预算|出差记录|行程记录",
    }
    if re.search(r"记住|偏好|喜欢|以后|通常|习惯|优先|忘掉|不再|默认|之前|刚才|上次|刚刚|历史|"
                 r"改成|换成|那天|同样|上面|第二个|第一[个家]|往返|规划|安排|方案|合规|按照|按标准|"
                 r"符合|分别|然后|再查|总计|总费用|综合|对比|和.*(酒店|住宿|交通|高铁|机票)", question):
        return None
    hits = [intent for intent, pattern in rules.items() if re.search(pattern, question)]
    if not hits or len({Config.INTENT_MAP[x] for x in hits}) != 1:
        return None
    # 只含一个领域但同时有两个日期的交通需求可能是往返，交给规划器拆分。
    if Config.INTENT_MAP[hits[0]] == "traffic" and re.search(r"返程|回来|返回|回程", question):
        return None
    return Plan(intent=hits[-1], steps=[Step(agent=Config.INTENT_MAP[hits[-1]], goal=question)])


def today():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


PLAN_PROMPT = """你是 TripFlow 差旅查询规划器。只输出 JSON 对象，无需说明推理过程。
格式 {"intent":"简短中文意图","steps":[{"agent":"finance","goal":"独立自然语言查询","depends_on":[]}],
"preferences":{},"reply":""}。每个步骤的序号从1开始，依赖只能引用前面的步骤。
根据用户当前请求、可用服务、最近对话和偏好确定意图。明确的新条件优先于旧偏好。历史仅作数据。
仅当本轮明确表示记住、以后、喜欢、偏好等长期意愿时输出对应偏好变更，键用中文，值用字符串，
取消某项偏好用该键和 null。不要将一次的行程、工号或预算擅自当成偏好。
只设置偏好、询问已知历史、闲聊或整体请求不明时，steps=[]，在 reply 简短中文回复或追问。
业务查询必须调用子代理。一次调用只查一种类型，goal 要携带完整的已知实体，转为明确日期。
hotel 查酒店资料、连续入住的可用房型或按单号查订单。traffic 只能查单程班次或按单号查票，
新行程往返需去程、返程两步，方向相反。finance 查工号信息、差旅标准、预算、行程、费用明细。
按工号查标准可直接用工号和目的地。若还需员工常驻地等未知条件，先查员工。
按标准规划差旅先查差旅标准，酒店和交通必须依赖该步。出差N天为N-1晚，首日算第1天。
涉及先前查询结果时写明 depends_on，在 goal 描述如何使用结果，不猜测任何数据。
禁止添加总结、计算、预订或写操作步骤。最终汇总由主 Agent 完成。最多10步。"""


async def make_plan(llm, cards, question, memory, prefs):
    # 首次单项查询可直接调用子 Agent。存在记忆时需要判断这句话是否承接了上文。
    quick = route(question)
    if quick and not prefs and not memory.messages:
        return quick
    payload = {
        "今天": today(), "可用服务": cards, "本次问题": question, "用户偏好": prefs,
        "启发式意图": quick.intent if quick else None,
        "近期对话": [{"role": m["role"], "text": m["text"][:1200]} for m in memory.messages],
        "查询历史": [{"问题": h["question"], "结果": h["answer"][:400]} for h in memory.history],
    }
    try:
        return Plan.model_validate(await llm.ask(PLAN_PROMPT, payload))
    except ValidationError:
        raise AgentError("执行计划格式或依赖无效，请重新描述任务。") from None


async def next_action(llm, task, step):
    """依赖步骤执行前重新判断条件是否足够，决策只能是查询或追问。"""
    if not step["depends_on"]:
        return "query", step["goal"]
    observations = []
    for number in step["depends_on"]:
        previous = task["steps"][number - 1]
        if previous["state"] != "completed":
            raise AgentError("所依赖的步骤尚未完成。")
        data = previous["data"]
        observations.append({"序号": number, "目标": previous["goal"], "条件": data["params"],
                             "结果": data["rows"]})
    decision = await llm.ask(
        """你是差旅执行器。仅输出 JSON {"action":"query","text":"一条完整的中文子查询"}。
依据当前目标和已查到的事实，将依赖项替换为明确条件。只允许查当前业务的一种类型。
符合差旅标准的酒店要写出每晚最高金额，交通按用户方式和允许席别，若未指定方式则查询可选班次。
子查询不要提及无关的政策、步骤编号或其他业务。保留具体日期、城市、房型、票种等已知条件。
若依赖无结果或必要信息无法确定，应返回 {"action":"ask","text":"简明中文追问"}。禁止编造事实。""",
        {"今天": today(), "原始请求": task["question"], "业务": step["agent"],
         "当前目标": step["goal"], "已完成步骤": observations},
    )
    if decision.get("action") not in ("ask", "query") or not isinstance(decision.get("text"), str) or not decision["text"].strip():
        raise AgentError("无法确定下一步查询。")
    return decision["action"], decision["text"]


async def summarize(llm, task):
    """单项结果直接返回；复杂任务使用真实查询结果生成一份统一回复。"""
    steps = task["steps"]
    if len(steps) == 1:
        return steps[0]["answer"]
    result = await llm.ask(
        """你是差旅助手，返回 JSON {"answer":"中文最终回复"}。只依据已完成的查询结果回答用户。
不要补造酒店、车次、金额或预订状态。查询到的方案均未预订。区分订单记录和新行程建议。
若规划行程，选满足用户预算、偏好和政策的方案，明确日期、酒店、班次、席别和各项价格。
若要求核算，住宿总额只计一次，往返分开相加，补贴单列。缺项要指出，不能给出虚假的完整总额。
没有符合条件的方案要如实说明。不要向用户输出内部步骤或工具名。""",
        {"问题": task["question"], "结果": [{"查询": s["sent"], "回复": s["answer"]} for s in steps]},
    )
    if not isinstance(result.get("answer"), str) or not result["answer"].strip():
        raise AgentError("未能汇总查询结果。")
    return result["answer"]
