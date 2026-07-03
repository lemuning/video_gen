import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import aiohttp

from app.config import settings
from app.domain.exceptions import ConfigError, VideoSubmitError, VideoTaskError
from app.utils.base64_util import estimate_duration


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SubmitResult:
    task_id: str
    payload: Dict[str, Any]


class WanVideoService:
    """
    DashScope 视频生成 API 封装（I2V / R2V）。
    注意：日志中不打印敏感 key；payload 可由调用方自行落盘（RunContext）。
    """

    def __init__(self) -> None:
        if not settings.DASHSCOPE_API_KEY:
            raise ConfigError("缺少环境变量 DASHSCOPE_API_KEY")
        self._headers = {
            "Authorization": f"Bearer {settings.DASHSCOPE_API_KEY}",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable",
        }

    def build_i2v_payload(self, *, text: str, image_base64: str) -> Dict[str, Any]:
        duration = estimate_duration(text)
        # prompt_template = """
        # # 核心指令（必须严格遵守）
        # 1. 视频主体：参考图像必须占据视频画面的核心主体位置，画面占比不低于80%
        # 2. 内容保真：严禁修改参考图像中的任何内容（包括文本、数值）
        # 3. 清晰度要求：确保参考图像中的所有文本、数值、图表元素清晰可辨，无模糊/遮挡/变形
        # 4. 口播要求：严格按照指定口播内容逐字朗读，不得增删、改写、漏读任何文字
        # 5. 数字人真实度：数字人形象必须高度写实，杜绝卡通化、过度美化、塑料感等虚假效果
        #
        # # 风格规范（统一执行）
        # ## 视觉风格
        # - 整体风格：商务正式，专业严谨
        # - 背景设计：蓝色科技风（主色调#1E88E5，低饱和度渐变，无杂乱元素）
        # - 镜头设置：中景固定镜头（无推拉摇移）
        # - 画面构图：保持参考图像原有构图，不做任何调整
        #
        # ## 数字人表现
        # - 手势动作：轻微自然的商务手势（如轻抬手臂、手掌微张），无夸张动作
        # - 语气节奏：自然匀速的商务讲解语气，无快慢突变
        # - 面部表情：中性自然的表情，无夸张、情绪化表现
        #
        # # 口播内容
        # {text}
        #     """.strip()

        return {
            "model": settings.MODEL_I2V,
            "input": {
                # "prompt": prompt_template.format(text=text),
                "prompt": (
                    "生成一个专业图表讲解数字人视频。\n\n"
                    "参考图片必须显示完整"

                    "风格要求：\n"
                    "- 数字人形象真实\n"
                    "- 商务正式\n"
                    "- 蓝色科技背景\n"
                    "- 中景固定镜头\n"
                    "- 轻微自然手势\n"
                    "- 自然匀速语气\n"
                    "- 不夸张表情\n"
                    "- 不改变画面构图\n\n"
                    f"口播内容：\n{text}\n\n"
                    "必须严格逐字朗读，不可改写。"
                ),
                "img_url": f"data:image/png;base64,{image_base64}",
            },
            "parameters": {
                "size": settings.VIDEO_SIZE,
                "duration": duration,
                "shot_type": settings.SHOT_TYPE,
                "audio": True,
                "seed": settings.DEFAULT_SEED,
            },
        }

    def build_r2v_payload(self, *, text: str, reference_urls: List[str]) -> Dict[str, Any]:
        if not reference_urls:
            raise ValueError("R2V 必须提供 reference_urls")
        duration = estimate_duration(text)
        return {
            "model": settings.MODEL_R2V,
            "input": {
                "prompt": (
                    "Character1是对Character2的介绍视频，基于参考视频Character1生成新视频，"
                    "视频风格与Character1严格保持一致。\n"
                    ""                    
                    "保证Character2的清晰度。\n"
                    "要求与Character1完全一致：\n"
                    "1. 数字人形象必须完全一致\n"
                    "2. 镜头角度完全一致\n"
                    "3. 背景风格完全一致\n"
                    "4. 光线一致\n"
                    "5. 服装一致\n"
                    "6. 表情风格一致\n"
                    "7. 仅修改口播内容\n\n"
                    f"新口播内容：\n{text}\n\n"
                    "禁止改变画面构图。"
                ),
                "reference_urls": reference_urls,
            },
            "negative_prompt":(
                "低分辨率、模糊、不清晰的图表字体、不正确的图表信息、错误的图形显示、低质量、残缺、多余的手指、比例不良等"
            ),
            "parameters": {
                "size": settings.VIDEO_SIZE,
                "duration": duration,
                "shot_type": settings.SHOT_TYPE,
                "audio": True,
                "seed": settings.DEFAULT_SEED,
            },
        }

    async def submit(self, session: aiohttp.ClientSession, payload: Dict[str, Any]) -> str:
        async with session.post(settings.VIDEO_API_URL, headers=self._headers, json=payload) as resp:
            data = await resp.json()
            if "output" not in data:
                raise VideoSubmitError(f"视频提交失败: {data}")
            return data["output"]["task_id"]

    async def poll_video_url(self, session: aiohttp.ClientSession, task_id: str) -> str:
        start = time.time()
        while True:
            if time.time() - start > settings.TASK_TIMEOUT_SECONDS:
                raise VideoTaskError(f"任务超时: {task_id}")
            async with session.get(
                settings.TASK_QUERY_URL.format(task_id),
                headers={"Authorization": f"Bearer {settings.DASHSCOPE_API_KEY}"},
            ) as resp:
                result = await resp.json()
                if "output" not in result:
                    raise VideoTaskError(f"查询任务异常: {result}")
                status = result["output"].get("task_status")
                logger.info("task status", extra={"task_id": task_id, "status": status})
                if status == "SUCCEEDED":
                    return result["output"]["video_url"]
                if status == "FAILED":
                    raise VideoTaskError(f"任务失败: {result}")
            await asyncio.sleep(settings.TASK_POLL_SECONDS)

    async def download(self, session: aiohttp.ClientSession, url: str) -> bytes:
        async with session.get(url) as resp:
            resp.raise_for_status()
            return await resp.read()

