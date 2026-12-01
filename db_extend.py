# -*- coding: utf-8 -*-
"""
数据库扩展脚本（配套 personal 中心 / 学习记录 / 智能推荐 功能）
新增两张表：
  - user_preferences   学习偏好标签（个人中心可增删，智能推荐据此刷新）
  - learning_sessions  每次学习会话记录（用于"本周学习时长"图表，按天汇总）

同时为演示用户(user_id=1)初始化一批真实的学习记录 / 收藏 / 本周学习会话，
数据全部关联爬取到的真实课程，保证统计卡片、完成率、周图表、收藏模块都有数据。
运行: python db_extend.py
"""
import random
import pymysql
from datetime import date, timedelta

from db_settings import DB_CONFIG

USER_ID = 1

# 默认学习偏好标签（与课程分类一一对应）
DEFAULT_TAGS = ['编程开发', '计算机基础', '考证考试', '专业课', '软件操作', '办公技能']

# 初始化学习记录：(分类, 进度, 是否收藏)
SEED_RECORDS = [
    ('编程开发', 60, 1),
    ('编程开发', 30, 0),
    ('计算机基础', 45, 1),
    ('考证考试', 80, 1),
    ('专业课', 100, 0),
    ('软件操作', 25, 1),
    ('办公技能', 100, 1),
    ('办公技能', 15, 0),
]


def main():
    conn = pymysql.connect(**DB_CONFIG)
    with conn.cursor() as c:
        # ---------- 1. 学习偏好标签表 ----------
        c.execute("""
            CREATE TABLE IF NOT EXISTS user_preferences (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL DEFAULT 1 COMMENT '用户ID',
                tag VARCHAR(100) NOT NULL COMMENT '偏好标签',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
                UNIQUE KEY uk_user_tag (user_id, tag)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """)
        print("已就绪 user_preferences 表")

        # ---------- 2. 学习会话表 ----------
        c.execute("""
            CREATE TABLE IF NOT EXISTS learning_sessions (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL DEFAULT 1 COMMENT '用户ID',
                course_id INT NOT NULL COMMENT '课程ID',
                minutes INT NOT NULL DEFAULT 0 COMMENT '本次学习分钟数',
                study_date DATE NOT NULL COMMENT '学习日期',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
                KEY idx_user_date (user_id, study_date)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """)
        print("已就绪 learning_sessions 表")

        # ---------- 3. 默认偏好标签 ----------
        for tag in DEFAULT_TAGS:
            c.execute(
                "INSERT IGNORE INTO user_preferences (user_id, tag) VALUES (%s, %s)",
                (USER_ID, tag)
            )
        conn.commit()
        c.execute("SELECT COUNT(*) AS n FROM user_preferences WHERE user_id=%s", (USER_ID,))
        print("偏好标签数:", c.fetchone()['n'])

        # ---------- 4. 初始化学习记录（关联真实课程） ----------
        c.execute("SELECT COUNT(*) AS n FROM learning_records WHERE user_id=%s", (USER_ID,))
        if c.fetchone()['n'] > 0:
            print("learning_records 已有数据，跳过学习记录初始化")
        else:
            course_ids = []
            used_ids = set()
            category_cursor = {}
            for category, progress, collected in SEED_RECORDS:
                # 候选池：B站课程 + 抖音/小红书手动预置课程 交错排列，
                # 让学习记录/收藏模块能覆盖三个平台的跳转链接
                c.execute("""
                    SELECT id FROM courses
                    WHERE category=%s AND source='b站'
                    ORDER BY views DESC LIMIT 6
                """, (category,))
                pool_bili = [r['id'] for r in c.fetchall()]
                c.execute("""
                    SELECT id FROM courses
                    WHERE category=%s AND source IN ('douyin','xiaohongshu')
                    ORDER BY id ASC LIMIT 6
                """, (category,))
                pool_other = [r['id'] for r in c.fetchall()]
                candidates = []
                for i in range(max(len(pool_bili), len(pool_other))):
                    if i < len(pool_bili):
                        candidates.append(pool_bili[i])
                    if i < len(pool_other):
                        candidates.append(pool_other[i])
                start = category_cursor.get(category, 0)
                course_id = None
                for idx in range(start, len(candidates)):
                    if candidates[idx] not in used_ids:
                        course_id = candidates[idx]
                        category_cursor[category] = idx + 1
                        break
                if course_id is None:
                    continue
                used_ids.add(course_id)
                # 累计学习时长（分钟）：进度越高时长越长
                total_time = int(progress * 2.4) + 25
                c.execute("""
                    INSERT INTO learning_records
                        (user_id, course_id, progress, collected, total_time, created_at, updated_at)
                    VALUES (%s, %s, %s, %s, %s, NOW(), NOW())
                """, (USER_ID, course_id, progress, collected, total_time))
                course_ids.append((course_id, total_time))
            conn.commit()
            print("已初始化学习记录:", len(course_ids), "条")

            # ---------- 5. 本周学习会话（周一~周日，用于周图表） ----------
            today = date.today()
            monday = today - timedelta(days=today.weekday())
            rnd = random.Random(20260920)
            plan = [150, 95, 180, 120, 165, 240, 90]  # 周一~周日 分钟数
            for i, minutes in enumerate(plan):
                study_day = monday + timedelta(days=i)
                if study_day > today:
                    break  # 未来日期不产生记录
                course_id = course_ids[i % len(course_ids)][0]
                c.execute("""
                    INSERT INTO learning_sessions (user_id, course_id, minutes, study_date)
                    VALUES (%s, %s, %s, %s)
                """, (USER_ID, course_id, minutes, study_day))
            conn.commit()
            print("已初始化本周学习会话")

        # ---------- 6. 同步 courses 表的 progress / collected 展示字段 ----------
        c.execute("UPDATE courses SET progress=0, collected=0")
        c.execute("""
            UPDATE courses c
            JOIN learning_records lr ON lr.course_id = c.id AND lr.user_id = %s
            SET c.progress = lr.progress, c.collected = lr.collected
        """, (USER_ID,))
        conn.commit()

        # ---------- 验证 ----------
        c.execute("SELECT COUNT(*) AS n, COALESCE(SUM(total_time),0) AS t FROM learning_records WHERE user_id=%s", (USER_ID,))
        r = c.fetchone()
        print(f"学习记录 {r['n']} 条，累计 {r['t']} 分钟 ≈ {round(r['t']/60,1)} 小时")
    conn.close()
    print("数据库扩展完成！")


if __name__ == '__main__':
    main()
