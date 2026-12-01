# -*- coding: utf-8 -*-
"""
数据库初始化脚本（项目配套）
- 备份旧的 courses 表数据到 courses_backup_<时间戳>.json
- 重建 courses 表（结构覆盖首页/资源库/详情/搜索/收藏全部所需字段）
- 从 data.json 导入 1000 条课程数据
- 创建 learning_records 学习记录表
运行: python db_init.py
"""
import json
import pymysql
from datetime import datetime

from db_settings import DB_CONFIG


def main():
    conn = pymysql.connect(**DB_CONFIG)
    with conn.cursor() as c:
        # 1. 备份旧表数据（若存在）
        c.execute("SHOW TABLES LIKE 'courses'")
        if c.fetchone():
            c.execute("SELECT * FROM courses")
            old = c.fetchall()
            fname = f"courses_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
            with open(fname, 'w', encoding='utf-8') as f:
                json.dump(old, f, ensure_ascii=False, default=str)
            print(f"已备份旧 courses 表 {len(old)} 条 -> {fname}")
            c.execute("DROP TABLE courses")
            print("已删除旧 courses 表")

        # 2. 重建 courses 表
        c.execute("""
            CREATE TABLE courses (
                id INT PRIMARY KEY,
                name VARCHAR(255) NOT NULL COMMENT '课程名称',
                title VARCHAR(255) NOT NULL COMMENT '课程名称(搜索用,与name一致)',
                category VARCHAR(100) DEFAULT NULL COMMENT '课程分类',
                description TEXT COMMENT '课程描述',
                image VARCHAR(500) DEFAULT NULL COMMENT '封面图',
                video_url VARCHAR(500) DEFAULT NULL COMMENT '视频链接',
                url VARCHAR(500) DEFAULT NULL COMMENT '视频链接(搜索兼容,与video_url一致)',
                source VARCHAR(100) DEFAULT NULL COMMENT '来源平台',
                sourceAuthor VARCHAR(255) DEFAULT NULL COMMENT '来源作者/团队',
                difficulty VARCHAR(50) DEFAULT NULL COMMENT '难度',
                rating DECIMAL(3,1) DEFAULT 4.0 COMMENT '评分',
                views INT DEFAULT 0 COMMENT '浏览量',
                duration INT DEFAULT 0 COMMENT '时长(分钟)',
                progress INT DEFAULT 0 COMMENT '进度',
                collected TINYINT(1) DEFAULT 0 COMMENT '是否收藏',
                tags TEXT COMMENT '标签(逗号分隔)'
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """)
        print("已创建新 courses 表")

        # 3. 从 data.json 导入
        with open('data.json', 'r', encoding='utf-8') as f:
            data = json.load(f)
        resources = data.get('resources', [])
        sql = """
            INSERT INTO courses (id, name, title, category, description, image,
                video_url, url, source, sourceAuthor, difficulty, rating, views,
                duration, progress, collected, tags)
            VALUES (%(id)s, %(name)s, %(name)s, %(category)s, %(description)s, %(image)s,
                %(video_url)s, %(video_url)s, %(source)s, %(sourceAuthor)s, %(difficulty)s,
                %(rating)s, %(views)s, %(duration)s, %(progress)s, %(collected)s, %(tags)s)
        """
        for r in resources:
            r = dict(r)
            r['tags'] = ','.join(r.get('tags', [])) if isinstance(r.get('tags'), list) else (r.get('tags') or '')
            r['rating'] = r.get('rating') or 4.0
            r['views'] = r.get('views') or 0
            r['duration'] = r.get('duration') or 0
            r['progress'] = r.get('progress') or 0
            r['collected'] = 1 if r.get('collected') else 0
            for k in ('name', 'category', 'description', 'image', 'video_url', 'source', 'sourceAuthor', 'difficulty'):
                r[k] = r.get(k) or ''
            c.execute(sql, r)
        conn.commit()
        print(f"已导入 {len(resources)} 条课程数据")

        # 4. 创建学习记录表
        c.execute("SHOW TABLES LIKE 'learning_records'")
        if not c.fetchone():
            c.execute("""
                CREATE TABLE learning_records (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    user_id INT NOT NULL DEFAULT 1 COMMENT '用户ID',
                    course_id INT NOT NULL COMMENT '课程ID',
                    progress INT DEFAULT 0 COMMENT '学习进度(0-100)',
                    collected TINYINT(1) DEFAULT 0 COMMENT '是否收藏',
                    total_time INT DEFAULT 0 COMMENT '累计学习时长(分钟)',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
                    UNIQUE KEY uk_user_course (user_id, course_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
            """)
            print("已创建 learning_records 表")
        else:
            print("learning_records 表已存在，跳过")

        # 验证
        c.execute("SELECT COUNT(*) AS n FROM courses")
        print("courses 表记录数:", c.fetchone()['n'])
    conn.close()
    print("数据库初始化完成！")


if __name__ == '__main__':
    main()
