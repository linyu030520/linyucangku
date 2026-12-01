import json
import os

# 清空data.json内容
DATA_FILE = 'data.json'

# 先读取现有数据，保留用户数据部分
if os.path.exists(DATA_FILE):
    with open(DATA_FILE, 'r', encoding='utf-8') as f:
        try:
            existing_data = json.load(f)
            user_data = existing_data.get('user_data', {})
        except:
            user_data = {}
else:
    user_data = {}

# 创建空的数据结构（只保留用户数据）
new_data = {
    'resources': [],
    'user_data': user_data
}

# 清空资源数据，让程序启动时重新生成
with open(DATA_FILE, 'w', encoding='utf-8') as f:
    json.dump(new_data, f, ensure_ascii=False, indent=2)

print('data.json已清空，程序重启后将重新生成包含视频URL的数据')
