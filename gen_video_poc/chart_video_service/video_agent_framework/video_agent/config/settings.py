import os

class Settings:
    DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
    VL_API_URL = os.getenv("VL_API_URL", "")
    VIDEO_API_URL = os.getenv("VIDEO_API_URL", "")
    TASK_QUERY_URL = os.getenv("TASK_QUERY_URL", "")
    MODEL_VL = os.getenv("MODEL_VL", "")
    MODEL_I2V = os.getenv("MODEL_I2V", "")
    MODEL_R2V = os.getenv("MODEL_R2V", "")
    SHOT_TYPE = "medium"
    DEFAULT_SEED = 42

settings = Settings()