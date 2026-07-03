import os
from dataclasses import dataclass


@dataclass
class Settings:
    # =============================
    # API 配置
    # =============================
    API_KEY: str = os.getenv(
        "DASHSCOPE_API_KEY",
        "sk-f052e58d676a4b81a23aaee8ea4a3c27"
    )

    VL_API_URL: str = os.getenv(
        "VL_API_URL",
        "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )

    VIDEO_API_URL: str = os.getenv(
        "VIDEO_API_URL",
        "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis"
    )

    TASK_QUERY_URL: str = os.getenv(
        "TASK_QUERY_URL",
        "https://dashscope.aliyuncs.com/api/v1/tasks/{}"
    )

    # =============================
    # 模型配置
    # =============================
    MODEL_VL: str = os.getenv("MODEL_VL", "qwen3-vl-plus")
    MODEL_I2V: str = os.getenv("MODEL_I2V", "wan2.6-i2v")
    MODEL_R2V: str = os.getenv("MODEL_R2V", "wan2.6-r2v-flash")

    # =============================
    # 视频参数
    # =============================
    MIN_DURATION: int = int(os.getenv("MIN_DURATION", 5))
    MAX_DURATION: int = int(os.getenv("MAX_DURATION", 15))

    DEFAULT_SEED: int = int(os.getenv("DEFAULT_SEED", 1234))
    VIDEO_SIZE: str = os.getenv("VIDEO_SIZE", "1280*720")
    SHOT_TYPE: str = os.getenv("SHOT_TYPE", "single")


# 全局配置实例
settings = Settings()