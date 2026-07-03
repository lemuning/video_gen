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

    # def build_i2v_payload(self, *, text: str, image_base64: str) -> Dict[str, Any]:
    #     duration = estimate_duration(text)
    #     # prompt_template = """
    #     # # 核心指令（必须严格遵守）
    #     # 1. 视频主体：参考图像必须占据视频画面的核心主体位置，画面占比不低于80%
    #     # 2. 内容保真：严禁修改参考图像中的任何内容（包括文本、数值）
    #     # 3. 清晰度要求：确保参考图像中的所有文本、数值、图表元素清晰可辨，无模糊/遮挡/变形
    #     # 4. 口播要求：严格按照指定口播内容逐字朗读，不得增删、改写、漏读任何文字
    #     # 5. 数字人真实度：数字人形象必须高度写实，杜绝卡通化、过度美化、塑料感等虚假效果
    #     #
    #     # # 风格规范（统一执行）
    #     # ## 视觉风格
    #     # - 整体风格：商务正式，专业严谨
    #     # - 背景设计：蓝色科技风（主色调#1E88E5，低饱和度渐变，无杂乱元素）
    #     # - 镜头设置：中景固定镜头（无推拉摇移）
    #     # - 画面构图：保持参考图像原有构图，不做任何调整
    #     #
    #     # ## 数字人表现
    #     # - 手势动作：轻微自然的商务手势（如轻抬手臂、手掌微张），无夸张动作
    #     # - 语气节奏：自然匀速的商务讲解语气，无快慢突变
    #     # - 面部表情：中性自然的表情，无夸张、情绪化表现
    #     #
    #     # # 口播内容
    #     # {text}
    #     #     """.strip()
    #
    #     return {
    #         "model": settings.MODEL_I2V,
    #         "input": {
    #             # "prompt": prompt_template.format(text=text),
    #             "prompt": (
    #                 "生成一个专业图表讲解数字人视频。\n\n"
    #                 "参考图片必须显示完整"
    #
    #                 "风格要求：\n"
    #                 "- 数字人形象真实\n"
    #                 "- 商务正式\n"
    #                 "- 蓝色科技背景\n"
    #                 "- 中景固定镜头\n"
    #                 "- 轻微自然手势\n"
    #                 "- 自然匀速语气\n"
    #                 "- 不夸张表情\n"
    #                 "- 不改变画面构图\n\n"
    #                 f"口播内容：\n{text}\n\n"
    #                 "必须严格逐字朗读，不可改写。"
    #             ),
    #             "img_url": f"data:image/png;base64,{image_base64}",
    #         },
    #         "parameters": {
    #             "size": settings.VIDEO_SIZE,
    #             "duration": duration,
    #             "shot_type": settings.SHOT_TYPE,
    #             "audio": True,
    #             "seed": settings.DEFAULT_SEED,
    #         },
    #     }

    # def build_r2v_payload(self, *, text: str, reference_urls: List[str]) -> Dict[str, Any]:
    #     if not reference_urls:
    #         raise ValueError("R2V 必须提供 reference_urls")
    #     duration = estimate_duration(text)
    #     return {
    #         "model": settings.MODEL_R2V,
    #         "input": {
    #             "prompt": (
    #                 "Character2是一张图表，Character3是数字人形象,"
    #                 "Character1是对Character2的介绍视频，"
    #                 f"口播内容：\n{text}\n\n是对Character2的介绍，基于口播内容和参考视频Character1生成新视频。"
    #                 "视频风格与Character1严格保持一致。\n"
    #                 ""
    #                 # "保证Character2的清晰度。\n"
    #                 # "要求与Character1完全一致：\n"
    #                 "1. 数字人形象必须完全一致\n"
    #                 "2. 镜头角度完全一致\n"
    #                 "3. 背景风格完全一致，视频整体背景统一\n"
    #                 "4. 光线一致\n"
    #                 "5. 服装一致\n"
    #                 "6. 表情风格一致\n"
    #                 "7. 仅修改口播内容\n\n"
    #                 "8. 视频布局要求：数字人放置在视频的左侧，右侧留白。\n\n"
    #                 f"新口播内容：\n{text}\n\n"
    #                 "禁止改变画面构图。"
    #             ),
    #             "reference_urls": reference_urls,
    #         },
    #         "negative_prompt":(
    #             "低分辨率、模糊、不清晰的图表字体、不正确的图表信息、错误的图形显示、低质量、残缺、多余的手指、比例不良等"
    #         ),
    #         "parameters": {
    #             "size": settings.VIDEO_SIZE,
    #             "duration": duration,
    #             "shot_type": settings.SHOT_TYPE,
    #             "audio": True,
    #             "seed": settings.DEFAULT_SEED,
    #         },
    #     }


        # 结构化提示词模板（分层指令，优先级清晰）
    #     prompt_template = """
    # # 核心生成规则（必须严格遵守）
    # 1. 参考基准：
    #    - Character1（参考视频）：作为视频风格/数字人动作/语气的唯一基准
    #    - Character2（图表）：作为视频右侧展示的核心内容，保证清晰度和内容准确性
    #    - Character3（数字人参考图像）：作为数字人形象的绝对基准，形象100%匹配
    # 2. 画面构图（强制要求）：
    #    - 视频整体布局：左侧显示数字人，右侧留白（留白区域占画面宽度的60%）
    #    - 数字人位置：固定在画面左侧（水平占比0%-40%），中景展示，不超出左侧区域
    #    - 留白区域：画面右侧（水平占比60%-100%）为纯留白，无任何多余元素
    #    - 构图固定：全程保持该布局，禁止任何构图调整/镜头移动
    #
    # # 风格一致性要求
    # 1. 数字人特征：
    #    - 形象：与Character3 100%一致（面部特征、发型、五官、体型无任何修改）
    #    - 服装：Character3完全一致（款式、颜色、材质无变化）
    #    - 表情/动作：与Character1风格一致（自然商务表情、轻微手势，无夸张动作）
    #    - 镜头角度：与Character1完全一致（中景固定镜头，无推拉摇移）
    #    - 光线：与Character1/数字人参考图像一致（亮度、阴影、色温无偏差）
    # 2. 背景要求：
    #    - 整体背景：全程统一（与Character1主背景风格一致，蓝色科技风优先）
    #    - 背景无干扰：留白区域为纯色/渐变背景，与整体背景风格统一，无杂乱元素
    #    - 背景延伸：数字人区域与留白区域的背景视觉连贯，无明显分割感
    #
    # # 内容生成规则
    # 1. 口播要求：严格按照指定文本逐字朗读，仅修改口播内容，语气/语速与Character1一致
    # 2. 图表展示：Character2（图表）显示在右侧留白区域的核心位置，保证：
    #    - 文本/数值清晰可辨，无模糊/遮挡/变形
    #    - 内容与原始图表完全一致，无任何修改
    #    - 图表大小适配留白区域，不超出右侧范围
    #
    # # 口播内容
    # {{text}}
    #     """.strip()
    #     prompt_template = """
    #     # 核心生成规则（必须严格遵守，优先级最高）
    #     1. 参考基准：
    #        - Character1（数字人参考图像）：作为数字人形象的绝对基准，形象100%匹配，无任何修改
    #     2. 画面构图（强制量化要求，全程无偏差）：
    #        - 视频整体布局：左侧20%区域显示数字人，右侧70%区域全程纯留白（无任何例外）
    #        - 数字人区域：严格限定在画面水平占比0%-20%范围内（包含身体、头部、手部、手势、肢体所有部分）
    #        - 手势/肢体约束：数字人的任何手势、动作、肢体摆动均不得超出左侧0%-30%区域，仅允许在该范围内做轻微商务手势
    #        - 留白区域：画面水平占比30%-100%为纯留白区域，全程无任何元素（无图表、无文字、无装饰、无多余背景）
    #        - 构图固定：全程保持该布局，禁止任何镜头移动、构图调整、画面缩放，帧帧严格符合比例
    #
    #     # 风格一致性要求
    #     1. 数字人特征：
    #        - 形象：与Character1 100%一致（面部特征、发型、五官、体型、肤色无任何修改）
    #        - 服装：与Character1完全一致（款式、颜色、材质、配饰无变化）
    #        - 表情/动作：自然商务表情，仅在左侧20%区域内做轻微、自然的手部手势（无大幅度动作）
    #        - 镜头角度：中景固定镜头（数字人中景展示，头部到腰部），无推拉摇移、无角度变化
    #        - 光线：与Character1一致（亮度、阴影、色温、光源方向无偏差）
    #     2. 背景要求：
    #        - 整体背景：全程统一（蓝色科技风，低饱和度渐变，无杂乱纹理）
    #        - 背景连贯性：数字人区域（0%-20%）与留白区域（30%-100%）的背景视觉无缝衔接，无明显分割线
    #        - 留白背景：30%-100%区域为与主背景风格统一的纯色/渐变留白，无任何干扰元素
    #
    #     # 内容生成规则
    #     1. 口播要求：严格按照指定文本逐字朗读，语气自然匀速，仅修改口播内容，语速与数字人轻微手势自然匹配
    #     # 口播内容
    #     {text}
    #     """.strip()
    def build_r2v_payload(self, *, text: str, reference_urls: List[str]) -> Dict[str, Any]:
        """
        构建R2V生成视频的请求体
        新增参数：
            human_ref_image_url: 数字人参考图像URL（base64或公网链接）
        """
        if not reference_urls:
            raise ValueError("R2V 必须提供 reference_urls")
        # if not human_ref_image_url:
        #     raise ValueError("必须提供数字人参考图像URL (human_ref_image_url)")

        duration = estimate_duration(text)

        prompt_template = """
        # 核心强制规则（违反则生成失败，优先级最高）
        1. 参考基准：
           - Character1（数字人参考图像）：仅用于匹配数字人面部/服装特征，位置/占比严格遵守以下规则
        2. 画面绝对边界（像素级约束）：
           - 数字人专属区域：画面左侧20%宽度范围（即从画面最左端到横向20%刻度线），这是数字人唯一可出现的区域
           - 绝对禁区：画面横向20%刻度线到最右端（占画面70%+10%冗余）为永久留白区，禁止任何数字人元素（头部/身体/手部/手指/手势/影子）进入
           - 留白定义：禁区内仅允许显示统一的蓝色科技风背景，无任何其他内容（无数字人、无图表、无文字、无装饰、无阴影延伸）
           - 构图锁死：全程固定画面比例，数字人位置、大小、占比帧帧不变，禁止任何形式的画面缩放/平移/裁剪

        # 数字人严格约束（无任何例外）
        1. 尺寸与位置：
           - 数字人整体尺寸：缩小至仅占左侧20%区域（中景，头部到腰部），宽度不超过画面20%，高度居中
           - 位置固定：数字人左边缘对齐画面最左端，右边缘严格对齐画面20%刻度线，不得向右偏移1像素
        2. 动作与手势（零越界）：
           - 手势范围：仅允许在数字人自身躯干范围内做轻微手势（如抬手至胸口、轻微翻手），手部/手指不得超出数字人身体轮廓
           - 肢体约束：手臂、手肘、手腕、手指任何部位不得越过画面20%刻度线，即使是瞬间的动作残影也禁止
           - 动作幅度：仅允许面部表情变化和颈部轻微转动，肩部及以上部位无大幅度动作，手臂基本保持贴近身体的状态

        # 风格与背景要求
        1. 数字人特征：
           - 形象匹配：面部/发型/五官/服装与Character1 100%一致，但尺寸严格按上述规则缩小
           - 镜头与光线：中景固定镜头（仅拍数字人上半身），光线仅覆盖左侧20%区域，无光线延伸至禁区
        2. 背景规则：
           - 统一背景：全画面为低饱和度蓝色科技风渐变背景，无任何图案/纹理
           - 背景衔接：左侧20%与右侧80%背景无缝衔接，无分割线，禁区内无任何视觉干扰
           - 无投影/阴影：数字人的影子仅出现在左侧20%区域内，禁止阴影延伸到禁区

        # 内容生成规则
        1. 口播要求：严格按指定文本逐字朗读，语气自然，仅动嘴唇，无大幅度面部动作
        # 口播内容
        {text}
        """.strip()
        # 负面提示词（强化禁止项）
        negative_prompt = """
        数字人占比超过20%、数字人右边缘超过画面20%刻度线、手部/手指进入画面右侧70%区域、
        手势伸展到画面50%处、数字人居中、数字人影子延伸到右侧、右侧留白区有任何数字人元素、
        画面缩放、镜头移动、数字人尺寸过大、手臂抬起超过胸口、手指指向右侧
        """

        return {
            "model": settings.MODEL_R2V,
            "input": {
                "prompt": prompt_template.format(text=text),
                "reference_urls": reference_urls,
                # 新增：数字人参考图像（单独字段，强化优先级）
                # "human_reference_image": human_ref_image_url,
                # 补充：明确指定背景统一的参考
                "background_reference": reference_urls[0]  # 取第一个参考视频作为背景基准
            },
            "negative_prompt": negative_prompt,
            "parameters": {
                "size": settings.VIDEO_SIZE,
                "duration": duration,
                "shot_type": settings.SHOT_TYPE,
                "audio": True,
                "seed": settings.DEFAULT_SEED,
                # 新增参数：强制固定构图和背景
                # "fixed_composition": True,
                # "unified_background": True,
                # "human_position": "left"  # 明确指定数字人位置
            },
        }

    def build_r2v_payload2(self, *, text: str, reference_urls: List[str]) -> Dict[str, Any]:
        """
        构建R2V生成视频的请求体
        """
        if not reference_urls:
            raise ValueError("R2V 必须提供 reference_urls")

        duration = estimate_duration(text)

        prompt_template = """
        # 核心复刻规则（违反则生成失败，优先级最高）
        1. 唯一参考基准：
           - Character1（参考视频）：作为视频所有维度的100%复刻基准，包括但不限于：
             ✅ 数字人位置（左侧20%区域）、尺寸、占比
             ✅ 数字人动作幅度、手势范围、表情风格
             ✅ 背景样式（蓝色科技风渐变）、光线、构图
             ✅ 镜头角度、画面比例、帧率、分辨率
        2. 唯一允许修改项：
           - 仅修改数字人的口播语音内容和对应的嘴唇动作，其余所有元素禁止任何变更

        # 强制复刻约束（无任何例外）
        1. 数字人复刻要求：
           - 位置与占比：严格复刻Character1中数字人的位置（左侧20%区域）、尺寸、右边缘边界，像素级对齐
           - 动作与手势：1:1复刻Character1中数字人的所有动作、手势、表情变化，仅嘴唇动作适配新口播内容
           - 肢体边界：数字人的手部/手指/手臂仍严格限制在左侧20%区域内，无任何越界
           - 形象特征：面部/发型/服装/光线/阴影与Character1完全一致，无任何视觉差异
        2. 画面复刻要求：
           - 背景：100%复刻Character1的蓝色科技风背景，包括渐变效果、色彩饱和度、无任何纹理
           - 构图：固定帧率/分辨率/画面比例，禁止任何镜头移动、缩放、裁剪、偏移
           - 留白区域：右侧70%留白区与Character1完全一致，无任何多余元素
           - 视觉效果：无新增阴影、光线、装饰，整体视觉风格与Character1零差异

        # 口播生成规则（仅此项可修改）
        1. 口播要求：
           - 严格按照指定文本逐字朗读，语气/语速/语调与Character1完全一致
           - 仅嘴唇动作适配新口播内容，面部其他区域（眼睛/眉毛/脸颊）复刻Character1的表情
           - 口播时长与Character1保持一致（若文本长度不同，自动适配语速，保证视频总时长不变）
        # 新口播内容
        {text}
            """.strip()
        # 强化负面提示词（禁止任何非口播的修改）
        negative_prompt = """
            数字人位置偏移、数字人占比变化、手势幅度改变、背景颜色/风格变化、
            光线差异、画面缩放/移动、新增任何视觉元素、删除任何原有元素、
            数字人表情变化（除嘴唇外）、肢体动作新增/删减、留白区域内容变更、
            分辨率/帧率变化、阴影位置变化、数字人形象微调、口播语速/语调变化
            """.strip()

        return {
            "model": settings.MODEL_R2V,
            "input": {
                "prompt": prompt_template.format(text=text),
                "reference_urls": reference_urls,
                # 新增：数字人参考图像（单独字段，强化优先级）
                # "human_reference_image": human_ref_image_url,
                # 补充：明确指定背景统一的参考
                "background_reference": reference_urls[0]  # 取第一个参考视频作为背景基准
            },
            "negative_prompt": negative_prompt,
            "parameters": {
                "size": settings.VIDEO_SIZE,
                "duration": duration,
                "shot_type": settings.SHOT_TYPE,
                "audio": True,
                "seed": settings.DEFAULT_SEED,
                # 新增参数：强制固定构图和背景
                # "fixed_composition": True,
                # "unified_background": True,
                # "human_position": "left"  # 明确指定数字人位置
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

