"""三个 MCP 服务共用的参数检查和只读查询流程。"""

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Any

import pymysql
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import Field, TypeAdapter, ValidationError

from config import Config


# 每个参数的类型和含义只声明一次。提示词和执行 SQL 前的校验共用这份定义。
Text = Annotated[str, Field(min_length=1, max_length=80)]
Money = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
Clock = Annotated[str, Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")]
TRIP_NO = (Annotated[str, Field(pattern=r"^TF[0-9]{13}$")], "出差单号，保留 TF 和全部数字")


@dataclass(frozen=True)
class Query:
    """一种查询由说明、固定 SQL、必填参数和可选参数组成。"""

    description: str
    sql: str
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()


def validate(spec: Query, params: dict, fields: dict) -> dict:
    """按当前模板的参数白名单校验。可选条件为空时在 SQL 中跳过对应筛选。"""
    if not isinstance(params, dict) or set(params) - set(spec.required + spec.optional):
        raise ValueError("参数不属于当前查询类型，请核对可用字段。")
    values = {}
    for key in spec.required + spec.optional:
        value = params.get(key)
        if isinstance(value, str):
            value = value.strip()
        if value is None or value == "":
            values[key] = None
            continue
        kind, label = fields[key]
        # 要求日期严格使用日历日期，避免数值被解析为 Unix 时间戳。
        if kind is date and (not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value)):
            raise ValueError(f"{key} 应为 YYYY-MM-DD。")
        if isinstance(value, bool) and kind is not bool:
            raise ValueError(f"{key} 不接受布尔值。")
        try:
            values[key] = TypeAdapter(kind).validate_python(value)
        except ValidationError:
            raise ValueError(f"{key} 参数无效，要求为{label}。") from None
    missing = [f"{key}（{fields[key][1]}）" for key in spec.required if values[key] is None]
    if missing:
        raise ValueError("请补充" + "、".join(missing))
    return values


def placeholders(sql: str) -> set[str]:
    """只从程序里的固定模板读取命名占位符，例如 %(city)s 对应 city。"""
    return set(re.findall(r"%\((\w+)\)s", sql))


def fetch(agent: str, sql: str, values: dict) -> list[dict]:
    """使用业务专属账号，固定 SQL 和参数分别交给驱动，整个事务仅允许读取。"""
    # 多种查询可复用一个模板。当前组合未开放的可选条件统一绑定为 NULL。
    # 例如按单号查费用时，TRIPS 模板中的年份、状态等条件全部跳过。
    bindings = {name: values.get(name) for name in placeholders(sql)}
    with pymysql.connect(
        **Config.get_db_config(agent), charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=8, read_timeout=20,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute("START TRANSACTION READ ONLY")
            cursor.execute(sql, bindings)
            return list(cursor.fetchall())


def build_server(agent: str, queries: dict[str, Query], fields: dict, check=None) -> FastMCP:
    """每个模块只注册一个业务工具。工具说明从查询定义生成，新增组合不必改调用流程。"""
    port = Config.MCP_PORTS[agent]
    server = FastMCP(
        f"TripFlow-{agent}", host="127.0.0.1", port=port, stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(
            allowed_hosts=[f"127.0.0.1:{port}", f"localhost:{port}"],
            allowed_origins=[f"http://127.0.0.1:{port}", f"http://localhost:{port}"],
        ),
    )
    instructions = ["仅传入 query_type 和 params。每次选择一个查询类型。"]
    for name, q in queries.items():
        # 新增查询组合时，在启动阶段发现字段名拼写错误，防止条件被静默忽略。
        keys = set(q.required + q.optional)
        sql_keys = placeholders(q.sql)
        if not keys <= sql_keys or not sql_keys <= fields.keys():
            raise ValueError(f"{agent}.{name} 的参数名、SQL 占位符和字段定义不一致。")
        instructions.append(f"{name} {q.description}。必填 {', '.join(q.required)}，可选 {', '.join(q.optional) or '无'}。")
    instructions.extend(f"{key}：{description}" for key, (_, description) in fields.items())

    @server.tool(name=f"query_{agent}", description="\n".join(instructions))
    def query(query_type: str, params: dict[str, Any]) -> dict[str, Any]:
        # 服务只接收结构化条件。即使上游已经提取实体，仍需在数据库边界校验。
        if query_type not in queries:
            raise ValueError("查询类型必须为 " + "、".join(queries))
        spec = queries[query_type]
        values = validate(spec, params, fields)
        if check:
            check(values)
        try:
            rows = fetch(agent, spec.sql, values)
        except pymysql.MySQLError:
            raise ValueError("数据库查询失败，请检查该业务的连接配置及服务状态。") from None
        # 回显实际采用的查询条件，便于核对实体提取结果。日期和金额保留精度。
        result = {"query_type": query_type, "params": {k: v for k, v in values.items() if v is not None},
                  "count": len(rows), "rows": rows}
        return json.loads(json.dumps(result, ensure_ascii=False, default=str))

    return server
