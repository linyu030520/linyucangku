# -*- coding: utf-8 -*-
"""
校园学习资源平台 - Flask 后端
数据全部来自 MySQL（courses / learning_records / user_preferences / learning_sessions）
页面：首页 / 资源库 / 智能推荐 / 学习记录 / 个人中心 / 课程详情
"""
from flask import Flask, render_template, jsonify, request
import pymysql
from pymysql import Error
from datetime import date, timedelta
import random

app = Flask(__name__)

# ==================== 全局配置 ====================
CURRENT_USER_ID = 1  # 当前登录用户（实际项目应从 session 获取）
WEEKLY_GOAL_HOURS = 15  # 每周学习目标（小时）
DEFAULT_PREFERENCE_TAGS = ['编程开发', '计算机基础', '考证考试', '专业课', '软件操作', '办公技能']

from db_settings import DB_CONFIG


# ==================== 数据库操作函数 ====================
def get_db_connection():
    """获取数据库连接"""
    try:
        return pymysql.connect(**DB_CONFIG)
    except Error as e:
        print(f"数据库连接失败: {e}")
        return None


def db_query(sql, params=None, mode='all'):
    """通用查询：mode = all / one"""
    connection = get_db_connection()
    if not connection:
        return [] if mode == 'all' else None
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params or ())
            return cursor.fetchall() if mode == 'all' else cursor.fetchone()
    except Error as e:
        print(f"查询失败: {e}\nSQL: {sql}")
        return [] if mode == 'all' else None
    finally:
        connection.close()


def db_write(sql, params=None):
    """通用写入（自动提交），返回受影响行数；失败返回 None"""
    connection = get_db_connection()
    if not connection:
        return None
    try:
        with connection.cursor() as cursor:
            rows = cursor.execute(sql, params or ())
        connection.commit()
        return rows
    except Error as e:
        print(f"写入失败: {e}\nSQL: {sql}")
        connection.rollback()
        return None
    finally:
        connection.close()


def ensure_tables():
    """确保扩展表存在，并初始化默认偏好标签"""
    db_write("""
        CREATE TABLE IF NOT EXISTS user_preferences (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL DEFAULT 1,
            tag VARCHAR(100) NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE KEY uk_user_tag (user_id, tag)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
    """)
    db_write("""
        CREATE TABLE IF NOT EXISTS learning_sessions (
            id INT AUTO_INCREMENT PRIMARY KEY,
            user_id INT NOT NULL DEFAULT 1,
            course_id INT NOT NULL,
            minutes INT NOT NULL DEFAULT 0,
            study_date DATE NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            KEY idx_user_date (user_id, study_date)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
    """)
    existing = db_query(
        "SELECT COUNT(*) AS n FROM user_preferences WHERE user_id=%s", (CURRENT_USER_ID,), 'one')
    if existing and existing['n'] == 0:
        for tag in DEFAULT_PREFERENCE_TAGS:
            db_write("INSERT IGNORE INTO user_preferences (user_id, tag) VALUES (%s, %s)",
                     (CURRENT_USER_ID, tag))


def get_all_courses_from_db():
    """
    从 MySQL 读取所有课程数据，并合并当前用户的学习进度 / 收藏状态
    （进度与收藏以 learning_records 为准）
    """
    sql = """
        SELECT c.*,
               COALESCE(lr.progress, 0)   AS progress,
               COALESCE(lr.collected, 0)  AS collected,
               COALESCE(lr.total_time, 0) AS total_time
        FROM courses c
        LEFT JOIN learning_records lr
               ON lr.course_id = c.id AND lr.user_id = %s
        ORDER BY c.id
    """
    return db_query(sql, (CURRENT_USER_ID,))


def get_preference_tags():
    """读取当前用户的偏好标签"""
    rows = db_query(
        "SELECT id, tag FROM user_preferences WHERE user_id=%s ORDER BY id",
        (CURRENT_USER_ID,))
    return rows or []


def week_range():
    """返回本周（周一~周日）日期列表"""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    return [monday + timedelta(days=i) for i in range(7)]


def compute_stats():
    """汇总学习统计（总时长 / 在学 / 完成 / 平均进度 / 收藏数 / 本周图表）"""
    summary = db_query("""
        SELECT COALESCE(SUM(total_time), 0) AS total_minutes,
               COUNT(*) AS total_courses,
               SUM(CASE WHEN progress >= 100 THEN 1 ELSE 0 END) AS completed_courses,
               SUM(CASE WHEN progress > 0 AND progress < 100 THEN 1 ELSE 0 END) AS in_progress_courses,
               SUM(CASE WHEN collected = 1 THEN 1 ELSE 0 END) AS collected_courses,
               COALESCE(AVG(CASE WHEN progress > 0 THEN progress END), 0) AS avg_progress
        FROM learning_records WHERE user_id = %s
    """, (CURRENT_USER_ID,), 'one') or {}

    total_minutes = int(summary.get('total_minutes') or 0)

    # 本周每日学习分钟数
    week_days = week_range()
    rows = db_query("""
        SELECT study_date, COALESCE(SUM(minutes), 0) AS minutes
        FROM learning_sessions
        WHERE user_id = %s AND study_date BETWEEN %s AND %s
        GROUP BY study_date
    """, (CURRENT_USER_ID, week_days[0], week_days[6]))
    minutes_map = {}
    for r in rows or []:
        key = r['study_date']
        minutes_map[str(key)] = int(r['minutes'] or 0)

    day_names = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
    weekly = []
    for i, d in enumerate(week_days):
        m = minutes_map.get(str(d), 0)
        weekly.append({
            'day': day_names[i],
            'date': str(d),
            'minutes': m,
            'hours': round(m / 60, 1),
            'is_today': d == date.today()
        })

    weekly_minutes = sum(item['minutes'] for item in weekly)
    today_minutes = next((item['minutes'] for item in weekly if item['is_today']), 0)

    return {
        'total_hours': round(total_minutes / 60, 1),
        'total_minutes': total_minutes,
        'total_courses': int(summary.get('total_courses') or 0),
        'completed_courses': int(summary.get('completed_courses') or 0),
        'in_progress_courses': int(summary.get('in_progress_courses') or 0),
        'collected_courses': int(summary.get('collected_courses') or 0),
        'avg_progress': round(float(summary.get('avg_progress') or 0)),
        'weekly': weekly,
        'weekly_minutes': weekly_minutes,
        'weekly_hours': round(weekly_minutes / 60, 1),
        'weekly_goal_hours': WEEKLY_GOAL_HOURS,
        'today_minutes': today_minutes,
        'today_hours': round(today_minutes / 60, 1)
    }


def course_matches_tag(course, tag):
    """判断课程是否属于某个偏好标签"""
    if not tag:
        return False
    tag_l = tag.strip().lower()
    if (course.get('category') or '') == tag:
        return True
    tags = (course.get('tags') or '')
    if tag_l in tags.lower():
        return True
    if tag_l in (course.get('title') or '').lower():
        return True
    if tag_l in (course.get('description') or '').lower():
        return True
    return False


def build_recommendations(pref_tags, offset=0, limit=8):
    """
    基于偏好标签生成推荐：
    每个标签各自组池 -> 池内按 offset 种子随机排序 -> 各池轮流抽取（跨标签均衡）
    池不足时用其他课程按分类补齐
    """
    courses = get_all_courses_from_db()
    if not courses:
        return [], []

    pools = []
    matched_tags = []
    for idx, tag in enumerate(pref_tags):
        pool = [c for c in courses if course_matches_tag(c, tag)]
        if not pool:
            continue
        rnd = random.Random(offset * 97 + idx * 13 + 7)
        rnd.shuffle(pool)
        pools.append(pool)
        matched_tags.append({'tag': tag, 'count': len(pool)})

    picked, seen = [], set()
    if pools:
        n = len(pools)
        round_index = 0
        # 每一轮都从不同标签开始轮转，保证所有偏好标签都能被覆盖到
        while len(picked) < limit and round_index < 500:
            start = (offset + round_index) % n
            for k in range(n):
                pool = pools[(start + k) % n]
                if round_index < len(pool):
                    item = pool[round_index]
                    if item['id'] not in seen:
                        picked.append(item)
                        seen.add(item['id'])
                        if len(picked) >= limit:
                            break
            if all(round_index >= len(p) for p in pools):
                break
            round_index += 1

    # 不足 limit 时，按分类均衡补齐（保证推荐覆盖多个方向）
    if len(picked) < limit:
        by_cat = {}
        for c in courses:
            if c['id'] in seen:
                continue
            by_cat.setdefault(c['category'] or '其他', []).append(c)
        rnd = random.Random(offset * 31 + 5)
        cat_pools = []
        for cat in sorted(by_cat.keys()):
            pool = by_cat[cat]
            rnd.shuffle(pool)
            cat_pools.append(pool)
        i = 0
        while len(picked) < limit and cat_pools and any(len(p) > i for p in cat_pools):
            for pool in cat_pools:
                if i < len(pool) and len(picked) < limit:
                    item = pool[i]
                    if item['id'] not in seen:
                        picked.append(item)
                        seen.add(item['id'])
            i += 1

    return picked[:limit], matched_tags


# ==================== 页面路由 ====================
@app.route('/')
def index():
    return render_template('home.html')


@app.route('/home.html')
def home():
    return render_template('home.html')


@app.route('/resource.html')
def resource():
    return render_template('resource.html')


@app.route('/detail.html')
def detail():
    item_id = request.args.get('id', 1)
    return render_template('detail.html', id=item_id)


@app.route('/ai-recommend.html')
def ai_recommend():
    return render_template('ai-recommend.html')


@app.route('/learning-record.html')
def learning_record():
    return render_template('learning-record.html')


@app.route('/profile.html')
def profile():
    return render_template('profile.html')


# ==================== 课程接口 ====================
@app.route('/api/courses', methods=['GET'])
def api_courses():
    courses = get_all_courses_from_db()
    return jsonify({'success': True, 'count': len(courses), 'data': courses})


@app.route('/api/courses/<int:course_id>', methods=['GET'])
def api_course_detail(course_id):
    sql = """
        SELECT c.*,
               COALESCE(lr.progress, 0)   AS progress,
               COALESCE(lr.collected, 0)  AS collected,
               COALESCE(lr.total_time, 0) AS total_time
        FROM courses c
        LEFT JOIN learning_records lr
               ON lr.course_id = c.id AND lr.user_id = %s
        WHERE c.id = %s
    """
    course = db_query(sql, (CURRENT_USER_ID, course_id), 'one')
    if course:
        return jsonify(course)
    return jsonify({'error': '课程不存在'}), 404


@app.route('/resourceList.json')
def resource_list():
    """兼容旧接口 - 返回课程数据（数据库真实数据）"""
    return jsonify(get_all_courses_from_db())


@app.route('/api/search')
def search():
    """搜索接口 - 支持关键词 / 分类 / 难度筛选"""
    keyword = request.args.get('keyword', '').strip()
    category = request.args.get('category', '').strip()
    difficulty = request.args.get('difficulty', '').strip()

    sql = """
        SELECT c.*,
               COALESCE(lr.progress, 0)   AS progress,
               COALESCE(lr.collected, 0)  AS collected,
               COALESCE(lr.total_time, 0) AS total_time
        FROM courses c
        LEFT JOIN learning_records lr
               ON lr.course_id = c.id AND lr.user_id = %s
        WHERE 1=1
    """
    params = [CURRENT_USER_ID]

    if category and category != '全部':
        sql += " AND c.category LIKE %s"
        params.append(f'%{category}%')
    if keyword:
        sql += " AND (c.title LIKE %s OR c.description LIKE %s OR c.tags LIKE %s)"
        params.extend([f'%{keyword}%'] * 3)
    if difficulty and difficulty != '全部':
        sql += " AND c.difficulty = %s"
        params.append(difficulty)

    rows = db_query(sql, params)
    if rows is None:
        return jsonify({'success': False, 'data': [], 'message': '搜索失败，数据库异常'})
    return jsonify({'success': True, 'count': len(rows), 'data': rows})


# ==================== 个人中心：学习偏好标签 ====================
@app.route('/api/preferences', methods=['GET'])
def api_get_preferences():
    ensure_tables()
    tags = get_preference_tags()
    return jsonify({'success': True, 'data': tags, 'count': len(tags)})


@app.route('/api/preferences', methods=['POST'])
def api_add_preference():
    data = request.get_json(silent=True) or {}
    tag = (data.get('tag') or '').strip()
    if not tag:
        return jsonify({'success': False, 'message': '标签不能为空'})
    if len(tag) > 20:
        return jsonify({'success': False, 'message': '标签长度不能超过 20 个字符'})
    if len(get_preference_tags()) >= 12:
        return jsonify({'success': False, 'message': '最多添加 12 个偏好标签'})

    rows = db_write(
        "INSERT IGNORE INTO user_preferences (user_id, tag) VALUES (%s, %s)",
        (CURRENT_USER_ID, tag))
    if rows is None:
        return jsonify({'success': False, 'message': '数据库写入失败'})
    if rows == 0:
        return jsonify({'success': False, 'message': '该标签已存在'})
    return jsonify({'success': True, 'data': get_preference_tags(), 'message': f'已添加标签「{tag}」'})


@app.route('/api/preferences/<int:pref_id>', methods=['DELETE'])
def api_delete_preference(pref_id):
    rows = db_write(
        "DELETE FROM user_preferences WHERE id=%s AND user_id=%s",
        (pref_id, CURRENT_USER_ID))
    if rows is None:
        return jsonify({'success': False, 'message': '数据库操作失败'})
    if rows == 0:
        return jsonify({'success': False, 'message': '标签不存在'})
    return jsonify({'success': True, 'data': get_preference_tags(), 'message': '已删除标签'})


# ==================== 智能推荐 ====================
@app.route('/api/recommendations', methods=['GET'])
def api_recommendations():
    ensure_tables()
    try:
        limit = max(1, min(int(request.args.get('limit', 8)), 24))
    except ValueError:
        limit = 8
    try:
        offset = max(0, int(request.args.get('offset', 0)))
    except ValueError:
        offset = 0

    tags = [t['tag'] for t in get_preference_tags()]
    items, matched_tags = build_recommendations(tags, offset, limit)
    total = db_query("SELECT COUNT(*) AS n FROM courses", None, 'one') or {'n': 0}

    return jsonify({
        'success': True,
        'data': items,
        'offset': offset,
        'preference_tags': tags,
        'matched_tags': matched_tags,
        'total_courses': int(total.get('n') or 0)
    })


# ==================== 收藏 ====================
@app.route('/api/collect/<int:course_id>', methods=['POST'])
def toggle_collect(course_id):
    """收藏 / 取消收藏（写入 learning_records.collected）"""
    existing = db_query(
        "SELECT id, collected FROM learning_records WHERE user_id=%s AND course_id=%s",
        (CURRENT_USER_ID, course_id), 'one')

    if existing:
        new_state = 0 if existing['collected'] else 1
        rows = db_write(
            "UPDATE learning_records SET collected=%s, updated_at=NOW() WHERE id=%s",
            (new_state, existing['id']))
        if rows is None:
            return jsonify({'success': False, 'message': '收藏失败'})
        collected = bool(new_state)
    else:
        course = db_query("SELECT id FROM courses WHERE id=%s", (course_id,), 'one')
        if not course:
            return jsonify({'success': False, 'message': '课程不存在'})
        rows = db_write("""
            INSERT INTO learning_records (user_id, course_id, progress, collected, total_time, created_at, updated_at)
            VALUES (%s, %s, 0, 1, 0, NOW(), NOW())
        """, (CURRENT_USER_ID, course_id))
        if rows is None:
            return jsonify({'success': False, 'message': '收藏失败'})
        collected = True

    # 同步 courses 表的展示字段
    db_write("UPDATE courses SET collected=%s WHERE id=%s", (1 if collected else 0, course_id))

    stats = compute_stats()
    return jsonify({
        'success': True,
        'collected': collected,
        'collected_courses': stats['collected_courses'],
        'message': '已添加到收藏' if collected else '已取消收藏'
    })


@app.route('/api/collected', methods=['GET'])
def api_collected():
    """收藏课程列表（供学习记录页「收藏资源」模块使用）"""
    rows = db_query("""
        SELECT c.id, c.name, c.title, c.category, c.description, c.image, c.url,
               c.video_url, c.source, c.sourceAuthor, c.difficulty, c.duration, c.views,
               lr.collected, lr.progress, lr.total_time, lr.updated_at
        FROM learning_records lr
        JOIN courses c ON c.id = lr.course_id
        WHERE lr.user_id = %s AND lr.collected = 1
        ORDER BY lr.updated_at DESC
    """, (CURRENT_USER_ID,))
    return jsonify({'success': True, 'data': rows or [], 'count': len(rows or [])})


# ==================== 学习记录 / 统计 ====================
@app.route('/api/learning-records', methods=['GET'])
def get_learning_records():
    """当前用户的学习记录（含课程信息）"""
    sql = """
        SELECT lr.id, lr.course_id, lr.progress, lr.collected, lr.total_time,
               lr.created_at, lr.updated_at,
               c.name, c.title, c.category, c.description, c.url, c.video_url,
               c.image, c.source, c.sourceAuthor, c.difficulty, c.rating,
               c.duration, c.views
        FROM learning_records lr
        LEFT JOIN courses c ON lr.course_id = c.id
        WHERE lr.user_id = %s
        ORDER BY lr.updated_at DESC
    """
    rows = db_query(sql, (CURRENT_USER_ID,))
    return jsonify({'success': True, 'data': rows or [], 'count': len(rows or [])})


@app.route('/api/record-study', methods=['POST'])
def record_study():
    """
    记录一次学习行为（点击学习记录中的课程卡片时调用）
    - 写入 learning_sessions（用于本周学习时长图表）
    - 累加 learning_records.total_time，推进 progress
    """
    data = request.get_json(silent=True) or {}
    course_id = data.get('course_id')
    try:
        minutes = int(data.get('minutes', 12))
    except (TypeError, ValueError):
        minutes = 12
    minutes = max(1, min(minutes, 180))

    if not course_id:
        return jsonify({'success': False, 'message': '缺少课程ID'})
    course = db_query("SELECT id FROM courses WHERE id=%s", (course_id,), 'one')
    if not course:
        return jsonify({'success': False, 'message': '课程不存在'})

    today = date.today()
    rows = db_write("""
        INSERT INTO learning_sessions (user_id, course_id, minutes, study_date, created_at)
        VALUES (%s, %s, %s, %s, NOW())
    """, (CURRENT_USER_ID, course_id, minutes, today))
    if rows is None:
        return jsonify({'success': False, 'message': '学习时长写入失败'})

    existing = db_query(
        "SELECT id, progress, total_time FROM learning_records WHERE user_id=%s AND course_id=%s",
        (CURRENT_USER_ID, course_id), 'one')

    if existing:
        new_progress = min(100, int(existing['progress'] or 0) + 10)
        db_write("""
            UPDATE learning_records
            SET total_time = total_time + %s, progress = %s, updated_at = NOW()
            WHERE id = %s
        """, (minutes, new_progress, existing['id']))
    else:
        new_progress = 10
        db_write("""
            INSERT INTO learning_records (user_id, course_id, progress, collected, total_time, created_at, updated_at)
            VALUES (%s, %s, %s, 0, %s, NOW(), NOW())
        """, (CURRENT_USER_ID, course_id, new_progress, minutes))

    db_write("UPDATE courses SET progress=%s WHERE id=%s", (new_progress, course_id))

    stats = compute_stats()
    return jsonify({
        'success': True,
        'data': {
            'course_id': course_id,
            'added_minutes': minutes,
            'progress': new_progress,
            'stats': stats
        },
        'message': f'已记录 {minutes} 分钟学习时长'
    })


@app.route('/api/update-learning-time', methods=['POST'])
def update_learning_time():
    """更新学习时长接口（课程详情页调用）"""
    data = request.get_json(silent=True) or {}
    course_id = data.get('course_id')
    try:
        duration_minutes = int(data.get('duration', 0))
    except (TypeError, ValueError):
        duration_minutes = 0
    duration_minutes = max(0, min(duration_minutes, 600))

    if not course_id:
        return jsonify({'success': False, 'message': '缺少课程ID'})
    if duration_minutes <= 0:
        return jsonify({'success': True, 'message': '时长不足，未记录'})

    today = date.today()
    db_write("""
        INSERT INTO learning_sessions (user_id, course_id, minutes, study_date, created_at)
        VALUES (%s, %s, %s, %s, NOW())
    """, (CURRENT_USER_ID, course_id, duration_minutes, today))

    existing = db_query(
        "SELECT id, progress FROM learning_records WHERE user_id=%s AND course_id=%s",
        (CURRENT_USER_ID, course_id), 'one')

    if existing:
        new_progress = min(100, int(existing['progress'] or 0) + 10)
        db_write("""
            UPDATE learning_records
            SET total_time = total_time + %s, progress = %s, updated_at = NOW()
            WHERE id = %s
        """, (duration_minutes, new_progress, existing['id']))
    else:
        new_progress = 10
        db_write("""
            INSERT INTO learning_records (user_id, course_id, progress, collected, total_time, created_at, updated_at)
            VALUES (%s, %s, %s, 0, %s, NOW(), NOW())
        """, (CURRENT_USER_ID, course_id, new_progress, duration_minutes))

    db_write("UPDATE courses SET progress=%s WHERE id=%s", (new_progress, course_id))
    return jsonify({'success': True, 'progress': new_progress})


@app.route('/api/update-progress', methods=['POST'])
def update_progress():
    """仅更新课程进度（详情页切换章节时同步到 MySQL）"""
    data = request.get_json(silent=True) or {}
    course_id = data.get('course_id')
    try:
        progress = int(data.get('progress', 0))
    except (TypeError, ValueError):
        progress = 0
    progress = max(0, min(progress, 100))

    if not course_id:
        return jsonify({'success': False, 'message': '缺少课程ID'})

    existing = db_query(
        "SELECT id FROM learning_records WHERE user_id=%s AND course_id=%s",
        (CURRENT_USER_ID, course_id), 'one')
    if existing:
        rows = db_write(
            "UPDATE learning_records SET progress=%s, updated_at=NOW() WHERE id=%s",
            (progress, existing['id']))
    else:
        rows = db_write("""
            INSERT INTO learning_records (user_id, course_id, progress, collected, total_time, created_at, updated_at)
            VALUES (%s, %s, %s, 0, 0, NOW(), NOW())
        """, (CURRENT_USER_ID, course_id, progress))

    if rows is None:
        return jsonify({'success': False, 'message': '更新失败'})
    db_write("UPDATE courses SET progress=%s WHERE id=%s", (progress, course_id))
    return jsonify({'success': True, 'progress': progress})


@app.route('/api/learning-stats', methods=['GET'])
def get_learning_stats():
    """学习统计（总时长 / 在学 / 完成 / 平均进度 / 本周图表）"""
    ensure_tables()
    return jsonify({'success': True, 'data': compute_stats()})


if __name__ == '__main__':
    ensure_tables()
    print("启动Flask服务器...")
    print("访问地址: http://127.0.0.1:5000")
    app.run(port=5000, debug=True, use_reloader=False)
