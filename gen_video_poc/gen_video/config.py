# =============================
# 配置（向后兼容层）
# =============================
# 注意：新代码请使用 app.config.settings
# 此文件仅用于向后兼容旧代码

import os
from app.config import settings

# 导出旧变量名，从新settings读取
DASHSCOPE_API_KEY = settings.DASHSCOPE_API_KEY or os.getenv("DASHSCOPE_API_KEY", "sk-f052e58d676a4b81a23aaee8ea4a3c27")
VL_API_URL = settings.VL_API_URL
VIDEO_API_URL = settings.VIDEO_API_URL
TASK_QUERY_URL = settings.TASK_QUERY_URL

MODEL_VL = settings.MODEL_VL
MODEL_I2V = settings.MODEL_I2V
MODEL_R2V = settings.MODEL_R2V

MIN_DURATION = settings.MIN_DURATION
MAX_DURATION = settings.MAX_DURATION
DEFAULT_SEED = settings.DEFAULT_SEED
VIDEO_SIZE = settings.VIDEO_SIZE
SHOT_TYPE = settings.SHOT_TYPE
