import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    # =============================
    # 基础
    # =============================
    OUTPUT_DIR: str = os.getenv("OUTPUT_DIR", os.path.join(os.getcwd(), "outputs"))
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()

    # =============================
    # DashScope / OpenAI Compatible
    # =============================
    DASHSCOPE_API_KEY: str = os.getenv("DASHSCOPE_API_KEY", "sk-f052e58d676a4b81a23aaee8ea4a3c27").strip()
    LLM_API_URL: str = os.getenv(
        "LLM_API_URL",
        "https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    VL_API_URL: str = os.getenv(
        "VL_API_URL",
        "https://dashscope.aliyuncs.com/compatible-mode/v1",
    ).strip()

    VIDEO_API_URL: str = os.getenv(
        "VIDEO_API_URL",
        "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis",
    ).strip()

    TASK_QUERY_URL: str = os.getenv(
        "TASK_QUERY_URL",
        "https://dashscope.aliyuncs.com/api/v1/tasks/{}",
    ).strip()

    # =============================
    # 模型
    # =============================
    MODEL_LLM: str = os.getenv("MODEL_LLM", "qwen-max").strip()
    MODEL_VL: str = os.getenv("MODEL_VL", "qwen3-vl-plus").strip()
    MODEL_I2V: str = os.getenv("MODEL_I2V", "wan2.6-i2v").strip()
    MODEL_R2V: str = os.getenv("MODEL_R2V", "wan2.6-r2v-flash").strip()
    MODEL_DATA: str = os.getenv("MODEL_DATA", "").strip()  # 可选：用于“拉取数据”的纯文本模型

    # =============================
    # 视频参数
    # =============================
    MIN_DURATION: int = int(os.getenv("MIN_DURATION", "4"))
    MAX_DURATION: int = int(os.getenv("MAX_DURATION", "10"))
    DEFAULT_SEED: int = int(os.getenv("DEFAULT_SEED", "1234"))
    VIDEO_SIZE: str = os.getenv("VIDEO_SIZE", "1280*720").strip()
    SHOT_TYPE: str = os.getenv("SHOT_TYPE", "single").strip()


    # =============================
    # 轮询/超时
    # =============================
    TASK_POLL_SECONDS: int = int(os.getenv("TASK_POLL_SECONDS", "6"))
    TASK_TIMEOUT_SECONDS: int = int(os.getenv("TASK_TIMEOUT_SECONDS", "1800"))


settings = Settings()

