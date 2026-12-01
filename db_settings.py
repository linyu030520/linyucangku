# -*- coding: utf-8 -*-
"""
数据库连接配置（集中管理，避免密码硬编码在业务代码里）。

优先级：环境变量 > 项目根目录 .env 文件 > 下方默认值。
.env 不纳入版本控制，请复制 .env.example 为 .env 后填写本机实际密码。
"""
import os

import pymysql

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv():
    """极简 .env 解析，不引入额外依赖；已存在的环境变量优先。"""
    path = os.path.join(BASE_DIR, '.env')
    if not os.path.isfile(path):
        return
    with open(path, encoding='utf-8') as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()

DB_CONFIG = {
    'host': os.environ.get('DB_HOST', '127.0.0.1'),
    'user': os.environ.get('DB_USER', 'root'),
    'password': os.environ.get('DB_PASSWORD', ''),
    'database': os.environ.get('DB_NAME', 'learning_platform'),
    'port': int(os.environ.get('DB_PORT', '3306')),
    'charset': 'utf8mb4',
    'cursorclass': pymysql.cursors.DictCursor,
}
