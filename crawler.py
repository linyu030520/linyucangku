# -*- coding: utf-8 -*-
"""
校园学习资源平台 - 技能学习类视频采集脚本
=========================================
目标：只采集「正经技能学习类视频」，过滤新闻/热点/娱乐/故事/闲聊等无关内容。

数据来源分工（source 字段标记平台）：
  1. b站 (www.bilibili.com)  —— 【爬虫抓取】公开搜索接口，按学习关键词精准抓取
  2. douyin (www.douyin.com) —— 【手动预置】不做爬虫，数据来自 manual_courses.py
  3. xiaohongshu            —— 【手动预置】不做爬虫，数据来自 manual_courses.py

为什么抖音 / 小红书不做爬虫：
  抖音搜索接口需要 a_bogus 签名 + 登录会话，小红书需要 x-s 签名 + 登录 Cookie，
  签名由平台页面 JS 实时生成，无登录态无法获取任何数据。
  因此这两个平台改为「手动预置课程链接」方式录入（见 manual_courses.py），
  不再启动浏览器渲染方案，也不会写入任何伪造数据。

分类（category）只使用 6 个真实技能分类，不再统一标成「校园学习」：
  编程开发 / 计算机基础 / 考证考试 / 软件操作 / 专业课 / 办公技能

反爬策略（仅 B站）：
  - 每次请求间随机延时（REQUEST_DELAY），控制访问频率
  - 携带浏览器 UA / Referer，并先访问站点获取 Cookie（buvid3 等）
  - 命中 412 风控时暂停后自动重试

入库流程：
  B站爬虫成功 -> 用爬虫数据；B站爬虫失败 -> 用 preset_courses.py 的 B站兜底数据
  再追加 manual_courses.py 的抖音 / 小红书手动预置课程，一并写入 MySQL

运行: python crawler.py
"""
import html as html_lib
import http.cookiejar
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import pymysql

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# ==================== 数据库配置 ====================
from db_settings import DB_CONFIG

# 访问延时（秒）：随机区间，控制请求频率，规避反爬
REQUEST_DELAY = (1.8, 3.2)

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

HEADERS = {
    'User-Agent': UA,
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    'Accept': 'application/json, text/plain, */*',
}

# ============================================================
# 一、学习主题配置：关键词 -> (分类, 主题标签, 难度)
# 分类只用 6 类：编程开发 / 计算机基础 / 考证考试 / 软件操作 / 专业课 / 办公技能
# ============================================================
SKILL_TOPICS = [
    # ========================================================
    # 重点扩充方向：Python / Java / MySQL / 计算机二级 / Office / 高数 / 线代 / Web前端
    # ========================================================
    # ---------------- Python ----------------
    ('Python零基础教程', '编程开发', 'Python', '入门'),
    ('Python基础语法教程', '编程开发', 'Python', '入门'),
    ('Python入门到精通教程', '编程开发', 'Python', '入门'),
    ('Python爬虫教程', '编程开发', 'Python', '进阶'),
    ('Python自动化办公教程', '编程开发', 'Python', '进阶'),
    ('Python面向对象编程教程', '编程开发', 'Python', '进阶'),
    ('Python项目实战教程', '编程开发', 'Python', '进阶'),

    # ---------------- Java ----------------
    ('Java零基础教程', '编程开发', 'Java', '入门'),
    ('Java基础语法教程', '编程开发', 'Java', '入门'),
    ('Java面向对象教程', '编程开发', 'Java', '进阶'),
    ('Java集合框架教程', '编程开发', 'Java', '进阶'),
    ('Java多线程教程', '编程开发', 'Java', '进阶'),
    ('Java SpringBoot教程', '编程开发', 'Java', '进阶'),
    ('Java项目实战教程', '编程开发', 'Java', '进阶'),

    # ---------------- MySQL / 数据库 ----------------
    ('MySQL数据库教程', '编程开发', '数据库', '入门'),
    ('SQL语句教程', '编程开发', '数据库', '入门'),
    ('MySQL索引优化教程', '编程开发', '数据库', '进阶'),
    ('数据库设计教程', '编程开发', '数据库', '进阶'),
    ('MySQL面试题讲解', '编程开发', '数据库', '进阶'),
    ('Redis缓存教程', '编程开发', 'Redis', '进阶'),

    # ---------------- Web 前端 ----------------
    ('前端HTML CSS JavaScript教程', '编程开发', '前端开发', '入门'),
    ('HTML5网页教程', '编程开发', '前端开发', '入门'),
    ('CSS布局教程', '编程开发', '前端开发', '入门'),
    ('JavaScript教程', '编程开发', '前端开发', '入门'),
    ('Vue前端框架教程', '编程开发', '前端开发', '进阶'),
    ('React入门教程', '编程开发', '前端开发', '进阶'),
    ('响应式网页设计教程', '编程开发', '前端开发', '入门'),

    # ---------------- 计算机二级 ----------------
    ('计算机二级考试教程', '计算机基础', '计算机二级', '入门'),
    ('计算机二级MS Office教程', '计算机基础', '计算机二级', '入门'),
    ('计算机二级C语言教程', '计算机基础', '计算机二级', '入门'),
    ('计算机二级Python教程', '计算机基础', '计算机二级', '入门'),
    ('计算机二级WPS教程', '计算机基础', '计算机二级', '入门'),
    ('计算机二级真题讲解', '计算机基础', '计算机二级', '入门'),

    # ---------------- Office 办公 ----------------
    ('Excel表格教程', '办公技能', 'Excel', '入门'),
    ('Excel函数教程', '办公技能', 'Excel函数', '进阶'),
    ('Excel数据透视表教程', '办公技能', 'Excel', '进阶'),
    ('Excel数据分析教程', '办公技能', 'Excel', '进阶'),
    ('Word排版教程', '办公技能', 'Word', '入门'),
    ('Word文档处理技巧教程', '办公技能', 'Word', '入门'),
    ('PPT制作教程', '办公技能', 'PPT', '入门'),
    ('PPT动画教程', '办公技能', 'PPT', '进阶'),
    ('WPS办公教程', '办公技能', 'WPS', '入门'),
    ('Office办公软件教程', '办公技能', '办公软件', '入门'),

    # ---------------- 高等数学 ----------------
    ('高等数学教程', '专业课', '高等数学', '基础'),
    ('高等数学极限教程', '专业课', '高等数学', '基础'),
    ('高等数学微分教程', '专业课', '高等数学', '基础'),
    ('高等数学积分教程', '专业课', '高等数学', '基础'),
    ('高数期末复习教程', '专业课', '高等数学', '基础'),

    # ---------------- 线性代数 ----------------
    ('线性代数教程', '专业课', '线性代数', '基础'),
    ('线性代数行列式教程', '专业课', '线性代数', '基础'),
    ('线性代数矩阵教程', '专业课', '线性代数', '基础'),
    ('线性代数特征值特征向量教程', '专业课', '线性代数', '进阶'),

    # ========================================================
    # 其余方向（保持原有覆盖）
    # ========================================================
    # ---------------- 编程开发 ----------------
    ('C语言程序设计教程', '编程开发', 'C语言', '入门'),
    ('数据结构与算法教程', '编程开发', '数据结构与算法', '进阶'),
    ('Linux入门教程', '编程开发', 'Linux', '入门'),
    ('Go语言入门教程', '编程开发', 'Go语言', '入门'),
    ('Python数据分析教程', '编程开发', '数据分析', '进阶'),
    ('机器学习入门教程', '编程开发', '机器学习', '进阶'),

    # ---------------- 计算机基础 ----------------
    ('计算机网络课程', '计算机基础', '计算机网络', '基础'),
    ('操作系统原理课程', '计算机基础', '操作系统', '进阶'),
    ('计算机组成原理课程', '计算机基础', '计算机组成原理', '进阶'),
    ('计算机三级网络技术教程', '计算机基础', '计算机三级', '进阶'),

    # ---------------- 考证考试 ----------------
    ('英语四级备考教程', '考证考试', '英语四级', '基础'),
    ('英语六级听力教程', '考证考试', '英语六级', '进阶'),
    ('教师资格证考试教程', '考证考试', '教师资格证', '基础'),
    ('考研数学复习教程', '考证考试', '考研数学', '进阶'),
    ('软考中级教程', '考证考试', '软考', '进阶'),
    ('初级会计职称教程', '考证考试', '初级会计', '基础'),
    ('普通话水平测试教程', '考证考试', '普通话', '入门'),

    # ---------------- 专业课（其他） ----------------
    ('概率论与数理统计教程', '专业课', '概率论与数理统计', '基础'),
    ('大学物理教程', '专业课', '大学物理', '基础'),
    ('微观经济学课程', '专业课', '微观经济学', '基础'),
    ('会计学原理课程', '专业课', '会计学原理', '基础'),
    ('电路分析基础课程', '专业课', '电路分析', '基础'),

    # ---------------- 软件操作 ----------------
    ('Photoshop教程', '软件操作', 'Photoshop', '入门'),
    ('Premiere视频剪辑教程', '软件操作', 'Premiere', '入门'),
    ('After Effects教程', '软件操作', 'After Effects', '进阶'),
    ('AutoCAD教程', '软件操作', 'AutoCAD', '入门'),
    ('剪映剪辑教程', '软件操作', '剪映', '入门'),

    # ---------------- 办公技能（其他） ----------------
    ('公文写作教程', '办公技能', '公文写作', '基础'),
]

# 主题相关性校验：标题/标签必须命中对应主题词，避免搜索结果里混入跨主题内容
# （例如搜“Python教程”却返回 Excel、Word 视频）
TOPIC_TOKENS = {
    'Python': ['python'],
    'Java': ['java'],
    'C语言': ['c语言', 'c 语言', 'c程序设计', 'c程序', 'c primer'],
    '前端开发': ['前端', 'html', 'css', 'javascript', 'js', 'vue', 'react', '网页'],
    '数据结构与算法': ['数据结构', '算法'],
    '数据库': ['mysql', '数据库', 'sql'],
    'Redis': ['redis', '缓存', 'nosql'],
    'Linux': ['linux', 'centos', 'ubuntu', 'shell', '命令'],
    'Go语言': ['go语言', 'golang'],
    '数据分析': ['数据分析', 'pandas', 'numpy', '数据可视化'],
    '机器学习': ['机器学习', '深度学习', '神经网络', '人工智能', 'ai'],
    '计算机网络': ['计算机网络', '网络协议', 'tcp', 'http', '网络原理', '网络工程'],
    '操作系统': ['操作系统'],
    '计算机组成原理': ['计算机组成', '组成原理'],
    '计算机二级': ['计算机二级', '二级ms', 'ms office', '二级office', 'office二级',
                   '二级python', '二级c', '二级wps', '二级access', '二级c语言',
                   '计算机二级真题', 'office真题'],
    '计算机三级': ['计算机三级', '三级网络', '三级数据库'],
    '英语四级': ['四级', 'cet4', 'cet-4'],
    '英语六级': ['六级', 'cet6', 'cet-6'],
    '教师资格证': ['教师资格'],
    '考研数学': ['考研数学', '数学一', '数学二', '数学三', '数一', '数二', '数三'],
    '软考': ['软考', '软件设计师', '软件评测', '信息系统项目管理', '网络工程师'],
    '初级会计': ['初级会计', '会计初级', '初级职称'],
    '普通话': ['普通话'],
    '高等数学': ['高等数学', '高数', '微积分', '极限', '导数', '积分'],
    '线性代数': ['线性代数', '线代'],
    '概率论与数理统计': ['概率论', '数理统计'],
    '大学物理': ['大学物理', '物理'],
    '微观经济学': ['微观经济', '经济学'],
    '会计学原理': ['会计学', '会计基础', '会计原理'],
    '电路分析': ['电路'],
    'Photoshop': ['photoshop', 'ps', '抠图', '修图', '人像精修'],
    'Premiere': ['premiere', 'pr剪辑', 'pr教程'],
    'After Effects': ['after effects', 'ae', '动效'],
    'AutoCAD': ['autocad', 'cad', 'solidworks'],
    '剪映': ['剪映'],
    'Excel': ['excel'],
    'Excel函数': ['excel', '函数', '公式'],
    'Word': ['word'],
    'PPT': ['ppt', '演示文稿'],
    'WPS': ['wps'],
    '办公软件': ['office', '办公软件', '办公自动化', 'wps', 'excel', 'word', 'ppt'],
    '公文写作': ['公文', '申论', '应用文写作'],
}


# ============================================================
# 二、内容过滤规则
# ============================================================
# 学习类关键词白名单：标题/标签/简介命中任一才收录
LEARNING_KEYWORDS = [
    # 通用学习词
    '教程', '课程', '教学', '讲解', '详解', '入门', '精通', '实战', '基础', '进阶',
    '公开课', '课堂', '讲义', '课件', '网课', '讲座', '速成', '系统课', '手把手',
    '知识点', '笔记', '习题', '案例', '原理', '方法论', '实操', '训练营',
    # 考试类
    '考试', '考研', '考证', '备考', '真题', '复习', '押题', '冲刺', '二级', '三级',
    '四级', '六级', '教师资格', '普通话', '软考', '会计职称', '期末',
    # 编程 / 计算机
    '编程', '开发', '代码', '算法', '数据结构', '数据库', '前端', '后端', '运维',
    'python', 'java', 'javascript', 'typescript', 'c语言', 'c++', 'go语言', 'rust',
    'linux', 'mysql', 'sql', 'html', 'css', 'vue', 'react', 'spring',
    'redis', 'html5', 'springboot', 'mybatis', 'maven', 'jvm',
    '计算机网络', '操作系统', '计算机组成', '编译原理', '人工智能', '机器学习',
    '深度学习', '数据分析', '爬虫', 'git', 'docker',
    # 软件操作
    'excel', 'word', 'ppt', 'wps', 'office', 'photoshop', 'ps教程', 'premiere',
    'after effects', 'autocad', 'solidworks', '剪辑', '修图', '调色', '排版',
    '办公软件', '办公技巧', '表格', '函数', '透视表', '数据透视',
    # 专业课
    '高等数学', '高数', '线性代数', '线代', '概率论', '微积分', '大学物理', '物理',
    '电路', '经济学', '会计', '金融', '统计学', '计量',
    # 语言
    '英语', '单词', '词汇', '语法', '口语', '听力', '阅读', '写作', '翻译', '论文',
]

# 无关内容关键词黑名单：命中则直接剔除（新闻/热点/娱乐/故事/闲聊等）
BLOCK_KEYWORDS = [
    # 新闻 / 热点事件
    '新闻', '时政', '时事', '热点事件', '热搜', '爆料', '吃瓜', '大事件', '通报',
    # 娱乐 / 明星 / 八卦
    '明星', '综艺', '八卦', '追星', '饭圈', '演唱会', '电影解说', '影视解说',
    '电视剧', '短剧', '微短剧', '番剧', '动漫解说', '纪录片解说',
    # 故事 / 情感 / 闲聊
    '情感故事', '婆媳', '恋爱技巧', '相亲', '彩礼', '心灵鸡汤', '闲聊', '吐槽',
    '日常vlog', 'vlog', '生活记录',
    # 玄学 / 命理
    '算命', '命理', '八字', '风水', '玄学', '星座运势', '塔罗', '占卜',
    # 泛娱乐内容
    '搞笑', '鬼畜', '沙雕', '吃播', '探店', '开箱', '街访', '挑战', '整活',
    '游戏实况', '游戏解说', '手游', '王者荣耀', '和平精英', '原神', '抽卡',
    '翻唱', '舞蹈', '颜值', '变装',
    # 带货 / 营销
    '带货', '直播回放', '商品推广', '优惠券', '点击购买',
    # 小说 / 漫画
    '小说', '听书', '漫画', '有声书',
    # 闲聊 / 观点 / 标题党（非教程类）
    '靠天赋', '靠运气', '学不会', '你怎么', '你觉得', '值得吗', '有用吗',
    '要不要学', '真的假的', '我劝你',
    # 杂项 / 蹭热度 / 非教程内容（扩充高质量过滤）
    '正确发音', '如何发音', '怎么读', '视频的画质', '捷径分享', '我的世界',
    '破解版', '很火', '是什么梗', '听说最近', '壁纸', '铃声',
]

# 标题里需要清洗掉的宣传性片段（保证标题简洁、一眼看出学习主题）
TITLE_PROMO_PATTERNS = [
    r'存下吧', r'很难找全', r'少走\d+%的?弯路', r'看完这一?套', r'学完即可就业',
    r'建议收藏', r'赶紧收藏', r'一键三连', r'拜托三连了?', r'点赞投币', r'收藏吃灰',
    r'全网最全', r'目前B站最全最细的?', r'B站最全最细的?', r'最全最细的?',
    r'从小白到大神', r'小白到大神', r'小白变大神', r'零基础也能学', r'有手就行',
    r'强烈推荐', r'不看后悔', r'保姆级', r'超详细', r'吐血整理',
    r'白嫖', r'免费领取', r'免费获取', r'限时免费', r'重磅开源',
    r'包含所有干货', r'干货满满', r'全是干货', r'干货', r'绝对干货',
    r'七天就能', r'\d+天就能', r'亲测有效',
    r'必看', r'全网最新最细最?实用', r'最细最实用', r'最用心',
    r'耗时\S{0,12}终于把', r'终于把', r'讲完了', r'讲完啦', r'拿走不谢',
    r'专为\S{0,8}打造', r'全程无废话', r'无废话', r'整整\d+集',
    r'花了\S{0,10}买的', r'现在分享给大家', r'分享给大家', r'最新版', r'新版',
    r'全B站', r'没有之一', r'全站最全', r'的?免费课程', r'的?免费教程',
]

# 括号内若命中这些词，说明是宣传性标注，连同括号一起删掉
PROMO_BRACKET_WORDS = [
    '最新版', '新版', '完整版', '高清', '合集', '推荐', '必看', '干货', '免费',
    'B站', 'up主', '自制', '搬运', '中字', '字幕', '无删减', '超清', '完结',
]
PROMO_BRACKET_RE = re.compile(r'^(全?\d+[集讲期课小时分钟]*|全\d+集.*)$')


def strip_tags(text):
    """去掉 HTML 标签并解码实体"""
    return html_lib.unescape(re.sub(r'<[^>]+>', '', text or '')).strip()


def polite_sleep():
    """请求间随机延时，控制访问频率，规避反爬"""
    time.sleep(random.uniform(*REQUEST_DELAY))


def is_skill_content(*texts):
    """判断是否为正经技能学习类内容：命中黑名单直接排除，否则需命中学习关键词"""
    blob = ' '.join(strip_tags(t) for t in texts if t).lower()
    if not blob:
        return False
    if any(b in blob for b in BLOCK_KEYWORDS):
        return False
    return any(k in blob for k in LEARNING_KEYWORDS)


def topic_relevant(blob, topic):
    """主题相关性校验：标题/标签需命中该主题的关键词，避免跨主题混入"""
    tokens = TOPIC_TOKENS.get(topic, [topic])
    b = (blob or '').lower()
    if not b:
        return False
    for tk in tokens:
        tk = tk.lower()
        if re.search(r'[a-z0-9]', tk):
            # 纯英文/数字主题词，要求单词边界，避免 java 命中 javascript
            if re.search(r'(?<![a-z0-9])' + re.escape(tk) + r'(?![a-z0-9])', b):
                return True
        elif tk in b:
            return True
    return False


def clean_title(raw):
    """清洗标题：去掉标签/宣传话术，得到简洁、一眼看出主题的标题"""
    t = strip_tags(raw)
    t = t.replace('\u200b', '').replace('\xa0', ' ').strip()
    if not t:
        return ''

    # 1) 去掉宣传性括号标注，例如【全748集】【2026最新版】【强烈推荐】
    def _bracket(m):
        inner = m.group(1).strip()
        inner = re.sub(r'[【\[（()）\]】]', '', inner).strip()   # 去掉嵌套括号
        if not inner:
            return ''
        if PROMO_BRACKET_RE.match(inner) or any(w in inner for w in PROMO_BRACKET_WORDS):
            return ''
        if re.fullmatch(r'[\d\s集讲期小时分钟全]+', inner):
            return ''
        return f'（{inner}）'
    t = re.sub(r'[【\[（(]([^】\]）)]{0,40})[】\]）)]', _bracket, t)

    # 2) 按句/分隔符拆分，逐段清除宣传话术
    pieces = []
    for seg in re.split(r'[！!？?，,、；;|｜]', t):
        seg = seg.strip(' ，,。.、;；:：-—~|')
        if not seg:
            continue
        for pat in TITLE_PROMO_PATTERNS:
            seg = re.sub(pat, '', seg)
        seg = re.sub(r'[+＋]{2,}', '', seg)
        seg = re.sub(r'[（(]\s*[）)]', '', seg)             # 去掉空括号
        seg = re.sub(r'^(19|20)\d{2}\s*年?\s*', '', seg)    # 去掉开头年份
        seg = seg.strip(' ，,。.、;；:：-—~|')
        seg = re.sub(r'^的+', '', seg).strip()
        # 丢掉纯数字/纯标点等无意义片段
        if re.fullmatch(r'[\d\s年月份\-—~|]+', seg):
            continue
        if len(seg) < 3:
            continue
        # 片段被已有片段包含则去重（如 “EXCEL” 与 “EXCEL教程”）
        low = seg.lower()
        if any(low in p.lower() or p.lower() in low for p in pieces):
            continue
        pieces.append(seg)
    t = '，'.join(pieces) if pieces else t

    # 3) 合并多余空格与标点，清理括号
    t = re.sub(r'\s+', ' ', t)
    t = re.sub(r'[，,]{2,}', '，', t)
    t = re.sub(r'^[）)\]】]+', '', t)
    t = re.sub(r'[（(\[【]+$', '', t)
    # 括号左右不配对时，去掉多余的右括号
    extra = t.count('）') - t.count('（')
    for _ in range(max(extra, 0)):
        t = t.replace('）', '', 1)
    t = t.strip(' ，,。.、;；:：-—~|')

    # 4) 超长标题截断（优先在自然分隔处断开，并去掉截断后残留的半截括号）
    if len(t) > 40:
        cut = -1
        for sep in ('，', '：', ' ', '、', '|'):
            cut = max(cut, t.rfind(sep, 18, 40))
        t = t[:cut] if cut >= 18 else t[:40]
    t = re.sub(r'[（(\[【][^）)\]】]*$', '', t)
    return t.strip(' ，,。.、;；:—~|')


def parse_bili_duration(text):
    """B站时长 '2398:14' / '12:34' / '1:02:03' -> 分钟"""
    nums = [int(x) for x in re.findall(r'\d+', str(text or ''))]
    if not nums:
        return 0
    if len(nums) == 1:
        return nums[0]
    if len(nums) == 2:
        return nums[0]
    return nums[0] * 60 + nums[1]


def build_opener():
    """带 Cookie 的请求器（先访问站点拿到 buvid3 等，避免被风控拦截）"""
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    opener.addheaders = [('User-Agent', UA),
                         ('Accept-Language', HEADERS['Accept-Language'])]
    return opener


def load_extra_cookies():
    """可选：从 cookies.json 读取额外 Cookie（用于 B站 防风控）"""
    path = os.path.join(BASE_DIR, 'cookies.json')
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception as e:
        print(f'[配置] cookies.json 读取失败: {e}')
        return {}


# ============================================================
# 三、B站：公开搜索接口（按学习关键词精准抓取）
# ============================================================
BILI_SEARCH_API = 'https://api.bilibili.com/x/web-interface/search/type'
BILI_HOME = 'https://www.bilibili.com/'

# 时长兜底（分钟）：B站搜索接口个别视频不返回 duration 字段，按分类取默认值，
# 保证入库的每条课程都带「时长」字段
DEFAULT_DURATION = {
    '编程开发': 45, '计算机基础': 40, '考证考试': 35,
    '专业课': 50, '软件操作': 30, '办公技能': 25,
}


def bili_fetch(opener, url, retries=3):
    """请求 B站接口；命中风控(412)时刷新 Cookie 并退避重试，返回 (json, opener)"""
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers={
            'User-Agent': UA,
            'Referer': BILI_HOME,
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': HEADERS['Accept-Language'],
        })
        try:
            raw = opener.open(req, timeout=25).read().decode('utf-8', 'ignore')
            return json.loads(raw), opener
        except urllib.error.HTTPError as e:
            if e.code in (412, 403, 429):
                wait = 20 + attempt * 25
                print(f'[b站] 触发风控({e.code})，等待 {wait}s 后换新会话重试...')
                time.sleep(wait)
                opener = build_opener()          # 重新获取 buvid3 等 Cookie
                try:
                    opener.open(BILI_HOME, timeout=20).read()
                except Exception:
                    pass
                continue
            print(f'[b站] 请求失败 HTTP {e.code}')
            return None, opener
        except Exception as e:
            print(f'[b站] 请求失败: {e}')
            return None, opener
    print('[b站] 多次重试仍被风控，跳过当前关键词')
    return None, opener


def crawl_bilibili(pages_per_keyword=2):
    """source = b站"""
    print('\n' + '=' * 60)
    print('[b站] 按技能学习关键词抓取（搜索接口）')
    print('=' * 60)

    opener = build_opener()
    try:
        opener.open(BILI_HOME, timeout=20).read()
    except Exception as e:
        print(f'[b站] 首页访问失败（继续尝试搜索）: {e}')

    cookies = load_extra_cookies()
    if cookies.get('bilibili'):
        print('[b站] 已加载 cookies.json 中的 bilibili Cookie')

    courses = []
    seen = set()
    blocked_titles = 0
    for kw, category, topic, difficulty in SKILL_TOPICS:
        got = 0
        for page in range(1, pages_per_keyword + 1):
            url = (f'{BILI_SEARCH_API}?search_type=video&keyword='
                   f'{urllib.parse.quote(kw)}&page={page}')
            data, opener = bili_fetch(opener, url)
            if data is None:
                break

            code = data.get('code')
            if code != 0:
                msg = data.get('message', '')
                print(f'[b站] “{kw}” 第{page}页返回 code={code} {msg}')
                if code == -412:
                    print('[b站] 触发风控，暂停 30 秒后继续...')
                    time.sleep(30)
                break

            results = (data.get('data') or {}).get('result') or []
            if not results:
                break

            for a in results:
                if a.get('type') != 'video':
                    continue
                bvid = (a.get('bvid') or '').strip()
                if not bvid or bvid in seen:
                    continue

                raw_title = strip_tags(a.get('title') or '')
                tag = a.get('tag') or ''
                desc = strip_tags(a.get('description') or '')
                # 严格过滤 1：排除新闻/热点/娱乐/故事/闲聊等无关内容
                if not is_skill_content(raw_title, tag, desc):
                    blocked_titles += 1
                    continue
                # 严格过滤 2：主题相关性（避免跨主题混入，如搜Python返回Excel）
                if not topic_relevant(raw_title + ' ' + tag, topic):
                    blocked_titles += 1
                    continue

                title = clean_title(a.get('title') or '')
                if len(title) < 6:
                    title = raw_title[:40]
                if len(title) < 6 or not topic_relevant(title, topic):
                    blocked_titles += 1
                    continue
                # 严格过滤 3：疑问句式（"…吗 / …呢"）属于话题讨论，不是正经教程
                if re.search(r'(吗|呢)[？?]?$', title):
                    blocked_titles += 1
                    continue

                seen.add(bvid)
                pic = (a.get('pic') or '').strip()
                if pic.startswith('//'):
                    pic = 'https:' + pic
                elif pic.startswith('http://'):
                    pic = 'https://' + pic[len('http://'):]

                author = (a.get('author') or '').strip() or 'B站UP主'
                full_desc = desc.replace('\n', ' ').strip()
                if len(full_desc) < 10:
                    full_desc = f'{topic}（{category}）技能学习视频，B站UP主：{author}'
                if len(full_desc) > 300:
                    full_desc = full_desc[:297] + '...'

                course_url = f'https://www.bilibili.com/video/{bvid}'
                duration = parse_bili_duration(a.get('duration'))
                if duration <= 0:
                    duration = DEFAULT_DURATION.get(category, 40)
                courses.append({
                    'name': title,
                    'title': title,
                    'category': category,
                    'description': full_desc,
                    'image': pic,
                    'video_url': course_url,
                    'url': course_url,
                    'source': 'b站',
                    'sourceAuthor': author,
                    'difficulty': difficulty,
                    'rating': None,
                    'views': int(a.get('play') or 0) or None,
                    'duration': duration,
                    'tags': f'{category},{topic}',
                })
                got += 1

            polite_sleep()

        print(f'[b站] {category:<6} | {topic:<12} 新增 {got:>3} 条（累计 {len(courses)}）')

    print(f'[b站] 完成：收录 {len(courses)} 条，过滤掉无关内容 {blocked_titles} 条')
    return courses


# ============================================================
# 四、入库
# ============================================================
def save_to_mysql(courses):
    """清空原有无效数据，写入 B站爬虫数据 + 抖音/小红书手动预置课程"""
    conn = pymysql.connect(**DB_CONFIG)
    try:
        with conn.cursor() as c:
            # 课程重录后 id 会重排，必须连带清掉引用旧课程 id 的记录，
            # 否则学习时长/收藏会指向不存在或错位的课程
            c.execute("DELETE FROM learning_sessions")
            c.execute("DELETE FROM learning_records")
            c.execute("DELETE FROM courses")
            conn.commit()

            sql = """
                INSERT INTO courses (id, name, title, category, description, image,
                    video_url, url, source, sourceAuthor, difficulty, rating, views,
                    duration, progress, collected, tags)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 0, 0, %s)
            """
            rows = []
            for i, x in enumerate(courses, start=1):
                rows.append((i, x['name'], x['title'], x['category'], x['description'],
                             x['image'], x['video_url'], x['url'], x['source'],
                             x['sourceAuthor'], x['difficulty'], x['rating'], x['views'],
                             x['duration'], x['tags']))
            c.executemany(sql, rows)
            conn.commit()

            c.execute("SELECT COUNT(*) AS n FROM courses")
            total = c.fetchone()['n']
            c.execute("SELECT category, COUNT(*) AS n FROM courses "
                      "GROUP BY category ORDER BY n DESC")
            stats = c.fetchall()
            c.execute("SELECT source, COUNT(*) AS n FROM courses "
                      "GROUP BY source ORDER BY n DESC")
            src_stats = c.fetchall()
    finally:
        conn.close()

    print('\n' + '=' * 60)
    print(f'入库完成！共 {total} 条真实技能学习类课程')
    print('分类分布:')
    for s in stats:
        print(f'  {s["category"]}: {s["n"]} 条')
    print('来源分布:')
    for s in src_stats:
        print(f'  {s["source"]}: {s["n"]} 条')
    print('=' * 60)


def _normalize(items, default_source):
    """把预置数据补齐成入库所需的字段结构"""
    courses = []
    for x in items:
        item = dict(x)
        item.setdefault('name', item.get('title', ''))
        item.setdefault('video_url', item.get('url', ''))
        item.setdefault('description', '')
        item.setdefault('image', '')
        item.setdefault('sourceAuthor', '')
        item.setdefault('difficulty', '入门')
        item.setdefault('tags', item.get('category', ''))
        item.setdefault('rating', None)
        item.setdefault('views', None)
        item.setdefault('duration', 0)
        item.setdefault('source', default_source)
        courses.append(item)
    return courses


def load_bili_fallback():
    """
    B站兜底数据：仅当 B站爬虫抓取失败时启用。
    数据来源 preset_courses.py（真实可访问的 B站公开学习视频，非伪造数据）。
    """
    try:
        from preset_courses import PRESET_COURSES
    except Exception as e:
        print(f'[B站兜底] 数据加载失败: {e}')
        return []
    courses = _normalize(PRESET_COURSES, default_source='b站')
    print(f'[B站兜底] 载入 {len(courses)} 条')
    return courses


def load_manual_courses():
    """
    抖音 / 小红书 手动预置课程：不做爬虫，直接读 manual_courses.py 并入库。
    （无登录态拿不到这两个平台的接口数据，签名由页面 JS 实时生成，
      故改用手动维护的课程链接，source 仍为 douyin / xiaohongshu）
    """
    try:
        from manual_courses import MANUAL_COURSES
    except Exception as e:
        print(f'[手动预置] 数据加载失败: {e}')
        return []
    courses = _normalize(MANUAL_COURSES, default_source='douyin')
    dy = sum(1 for c in courses if c['source'] == 'douyin')
    xhs = sum(1 for c in courses if c['source'] == 'xiaohongshu')
    print(f'[手动预置] 载入 {len(courses)} 条（douyin {dy} / xiaohongshu {xhs}）')
    return courses


def weave_platforms(bili, manual, step=3):
    """
    把抖音 / 小红书手动预置课程均匀穿插进 B站 数据里（默认每 3 条插 1 条），
    让首页/资源库首屏能同时看到三个平台的课程卡片，避免手动预置数据全部沉底。
    """
    out, mi = [], 0
    for i, item in enumerate(bili):
        out.append(item)
        if (i + 1) % step == 0 and mi < len(manual):
            out.append(manual[mi])
            mi += 1
    out.extend(manual[mi:])
    return out


def main():
    print('=' * 60)
    print('校园学习资源平台 - 技能学习类视频采集')
    print('  B站       -> 爬虫抓取')
    print('  抖音/小红书 -> 手动预置链接（不爬取）')
    print('抓取范围: 编程开发 / 计算机基础 / 考证考试 / 软件操作 / 专业课 / 办公技能')
    print(f'学习方向: {len(SKILL_TOPICS)} 个关键词（重点：Python / Java / MySQL / '
          f'计算机二级 / Office / 高数 / 线代 / Web前端）')
    print(f'请求延时: {REQUEST_DELAY[0]}~{REQUEST_DELAY[1]} 秒/次')
    print('=' * 60)

    # 1) B站：爬虫抓取，失败则用 B站兜底数据
    bili = crawl_bilibili(pages_per_keyword=3)
    if not bili:
        print('\n' + '=' * 60)
        print('B站爬虫未抓到数据，启用 preset_courses.py 的 B站兜底课程')
        print('=' * 60)
        bili = load_bili_fallback()

    # 2) 抖音 / 小红书：手动预置链接，不做爬虫
    manual = load_manual_courses()

    if not bili and not manual:
        print('\n没有任何课程数据，数据库保持原样（不会写入伪造数据）')
        return

    # 3) 三平台数据交错排列后入库
    courses = weave_platforms(bili, manual)
    print(f'\n合并后共 {len(courses)} 条（B站 {len(bili)} + 手动预置 {len(manual)}）')
    save_to_mysql(courses)


if __name__ == '__main__':
    main()
