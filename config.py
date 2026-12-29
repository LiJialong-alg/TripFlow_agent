"""TripFlow 的统一配置。读取本地 .env 需要 python-dotenv。"""

import os
from pathlib import Path

from dotenv import load_dotenv


# config.py 放在项目根目录。通过文件自身的位置计算路径，
# 从其他目录启动程序时，也能找到同一份 .env 和日志文件。
PROJECT_ROOT = Path(__file__).resolve().parent

# 优先使用系统环境变量，.env 只补充系统中没有设置的配置项。
load_dotenv(PROJECT_ROOT / ".env", override=False)


class Config:
    """集中管理路由 Agent 和三个业务 Agent 使用的配置。"""

    # 默认使用开发环境。部署时可通过系统环境变量 APP_ENV 切换环境。
    APP_ENV = os.getenv("APP_ENV", "development").strip().lower()

    # DeepSeek 的 API 基础地址、密钥和模型名称。
    # 密钥只从环境变量读取，避免将真实密钥写进源代码。
    DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
    DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")

    # 这里只定义日志路径，不创建目录或文件。
    LOG_FILE = PROJECT_ROOT / "logs" / "tripflow.log"

    # 路由 Agent 识别出用户意图后，用这个字典查找负责处理的业务 Agent。
    # 例如，“查询酒店”对应 hotel，再用 hotel 查找下方的查询接口地址。
    INTENT_MAP = {
        "查询酒店": "hotel",
        "查询交通": "traffic",
        "查询员工信息": "finance",
        "查询差旅标准": "finance",
        "核算差旅费用": "finance",
    }

    # 三个子 Agent 的 A2A JSON-RPC 入口，主 Agent 通过各端口的 Agent Card 发现能力。
    QUERY_URLS = {
        "hotel": os.getenv("HOTEL_QUERY_URL", "http://127.0.0.1:8001/query"),
        "traffic": os.getenv("TRAFFIC_QUERY_URL", "http://127.0.0.1:8002/query"),
        "finance": os.getenv("FINANCE_QUERY_URL", "http://127.0.0.1:8003/query"),
    }

    # MCP 使用独立端口，保留上面的 8001～8003 给后续业务 Agent。
    # 目前只允许本机访问，三个服务的 Streamable HTTP 路径均为 /mcp。
    MCP_PORTS = {
        "hotel": int(os.getenv("HOTEL_MCP_PORT", "8101")),
        "traffic": int(os.getenv("TRAFFIC_MCP_PORT", "8102")),
        "finance": int(os.getenv("FINANCE_MCP_PORT", "8103")),
    }

    # 三个环境共用同一台 MySQL 服务器，各业务分别使用自己的库和账号。
    DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
    DB_PORT = int(os.getenv("DB_PORT", "3306"))
    ENVIRONMENTS = ("development", "testing", "production")
    MAIN_PORT = int(os.getenv("MAIN_PORT", "8000"))

    @classmethod
    def memory_db(cls) -> dict:
        """主 Agent 单独存储记忆，不使用三个业务库的账号。"""
        return {
            "host": cls.DB_HOST, "port": cls.DB_PORT, "charset": "utf8mb4",
            "user": os.environ["MEMORY_DB_USER"], "password": os.environ["MEMORY_DB_PASSWORD"],
            "database": os.environ["MEMORY_DB_NAME"], "connect_timeout": 8,
            "read_timeout": 20, "write_timeout": 20,
        }

    @classmethod
    def get_db_config(cls, agent: str, env: str | None = None) -> dict[str, str | int]:
        """获取指定业务的数据库连接参数，不建立数据库连接。

        agent 是业务标识，可选 hotel、traffic、finance。
        env 省略时使用 APP_ENV。保留环境校验，三个环境始终连接同一组库。
        注意：开发或测试时修改数据，也会影响生产环境。

        示例：
            Config.get_db_config("hotel")             # 当前环境的酒店库
            Config.get_db_config("traffic", "testing")  # 测试环境的交通库
        """
        environment = cls.APP_ENV if env is None else env.strip().lower()

        # 环境名或业务标识拼错时直接报错，避免误用其他数据库。
        if environment not in cls.ENVIRONMENTS:
            raise ValueError(f"未知环境 {environment!r}，可选值为 development、testing、production")
        if agent not in ("hotel", "traffic", "finance"):
            raise ValueError(f"未知业务 {agent!r}，可选值为 hotel、traffic、finance")

        # 例如，酒店业务只读取 HOTEL_DB_USER、HOTEL_DB_PASSWORD 和 HOTEL_DB_NAME。
        prefix = agent.upper()
        return {
            "host": cls.DB_HOST,
            "port": cls.DB_PORT,
            "user": os.getenv(f"{prefix}_DB_USER", ""),
            "password": os.getenv(f"{prefix}_DB_PASSWORD", ""),
            "database": os.getenv(f"{prefix}_DB_NAME", f"{agent}_db"),
        }
