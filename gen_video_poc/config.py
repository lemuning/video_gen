# =============================
# 配置
# =============================


import os

# DASHSCOPE_API_KEY = os.getenv("sk-f052e58d676a4b81a23aaee8ea4a3c27")
DASHSCOPE_API_KEY = "sk-f052e58d676a4b81a23aaee8ea4a3c27"
VL_API_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
VIDEO_API_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis"
TASK_QUERY_URL = "https://dashscope.aliyuncs.com/api/v1/tasks/{}"

MODEL_VL = "qwen3-vl-plus"
MODEL_I2V = "wan2.6-i2v"
MODEL_R2V = "wan2.6-r2v-flash"

MIN_DURATION = 5
MAX_DURATION = 15
DEFAULT_SEED = 1234
VIDEO_SIZE = "1280*720"
SHOT_TYPE = "single"
