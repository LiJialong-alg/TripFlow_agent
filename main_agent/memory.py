"""主 Agent 的四类记忆。MySQL 负责持久化，内存只保存当前需要的窗口。"""

import asyncio
import json
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass, field

import pymysql

from config import Config


@dataclass
class Session:
    messages: list = field(default_factory=list)   # 最近 6 轮对话
    task: dict = field(default_factory=dict)       # 当前或最近一次任务的完整执行现场
    history: list = field(default_factory=list)    # 最近 10 次子 Agent 调用

    def say(self, role, text):
        self.messages.append({"role": role, "text": text})
        self.messages = self.messages[-12:]


def encode(value):
    return json.dumps(value, ensure_ascii=False)


class Memory:
    def __init__(self):
        self.preferences = {}
        self.sessions = {}
        # 同一用户的偏好可以跨会话共享，因此按用户串行保存，避免同时更新互相覆盖。
        self.locks = defaultdict(asyncio.Lock)

    def load(self):
        """启动时一次性恢复所有会话。历史表保留全部记录，窗口按各会话分别截取。"""
        with pymysql.connect(**Config.memory_db()) as conn, conn.cursor() as cur:
            cur.execute("SELECT user_id, preferences FROM user_preferences")
            self.preferences = {user: json.loads(prefs) for user, prefs in cur}
            cur.execute("SELECT user_id, session_id, messages, task_context FROM sessions")
            self.sessions = {(u, s): Session(json.loads(msg), json.loads(task)) for u, s, msg, task in cur}
            cur.execute("""
                SELECT user_id, session_id, agent, question, state, answer FROM (
                    SELECT user_id, session_id, agent, question, state, answer, id,
                           ROW_NUMBER() OVER (PARTITION BY user_id, session_id ORDER BY id DESC) AS rn
                    FROM query_history
                ) recent WHERE rn <= 10 ORDER BY id
            """)
            for u, s, agent, question, state, answer in cur:
                self.sessions[u, s].history.append(dict(agent=agent, question=question, state=state, answer=answer))

    def snapshot(self, user, session):
        # 处理中的修改先放在副本，数据库提交成功后才替换已保存的内存视图。
        return deepcopy(self.sessions.get((user, session), Session())), self.preferences.get(user, {}).copy()

    def _write(self, user, session, memory, prefs, event):
        """一次事务同时保存步骤结果、对话和查询历史，防止恢复时进度与历史不符。"""
        with pymysql.connect(**Config.memory_db()) as conn, conn.cursor() as cur:
            if prefs != self.preferences.get(user, {}):
                cur.execute("""
                    INSERT INTO user_preferences (user_id, preferences) VALUES (%s,%s)
                    ON DUPLICATE KEY UPDATE preferences=%s
                """, (user, encode(prefs), encode(prefs)))
            messages, task = encode(memory.messages), encode(memory.task)
            cur.execute("""
                INSERT INTO sessions (user_id, session_id, messages, task_context) VALUES (%s,%s,%s,%s)
                ON DUPLICATE KEY UPDATE messages=%s, task_context=%s
            """, (user, session, messages, task, messages, task))
            if event:
                cur.execute("""
                    INSERT INTO query_history (user_id, session_id, task_id, step_no, agent, question, state, answer)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                """, (user, session, memory.task["id"], event["step"], event["agent"],
                      event["question"], event["state"], event["answer"]))
            conn.commit()

    async def save(self, user, session, memory, prefs, event=None):
        # PyMySQL 是同步驱动，放在线程中执行，不阻塞其他用户的 HTTP 请求。
        await asyncio.to_thread(self._write, user, session, memory, prefs, event)
        if event:
            memory.history.append({k: event[k] for k in ("agent", "question", "state", "answer")})
            memory.history = memory.history[-10:]
        self.sessions[user, session] = deepcopy(memory)
        self.preferences[user] = prefs.copy()
