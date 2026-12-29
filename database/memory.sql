-- 主 Agent 的独立记忆库。建表由管理账号执行，运行时只授予数据读写权限。
CREATE DATABASE IF NOT EXISTS tripflow_memory CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
USE tripflow_memory;

-- 偏好跨会话共享。只有用户明确表达长期偏好时才更新。
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id VARCHAR(64) PRIMARY KEY,
    preferences JSON NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- 对话窗口与任务进度按用户和会话双重隔离，任务包含计划、依赖、观察结果、A2A 任务标识。
CREATE TABLE IF NOT EXISTS sessions (
    user_id VARCHAR(64) NOT NULL,
    session_id VARCHAR(64) NOT NULL,
    messages JSON NOT NULL,
    task_context JSON NOT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, session_id)
);

-- 每次实际发送的查询保留一条记录，含追问和失败。重启时只恢复每个会话最近的记录。
CREATE TABLE IF NOT EXISTS query_history (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(64) NOT NULL,
    session_id VARCHAR(64) NOT NULL,
    task_id CHAR(32) NOT NULL,
    step_no INT NOT NULL,
    agent VARCHAR(16) NOT NULL,
    question TEXT NOT NULL,
    state VARCHAR(24) NOT NULL,
    answer TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_session (user_id, session_id, id)
);
