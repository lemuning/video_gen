# import json
# import logging
# import re
# from dataclasses import dataclass
# from typing import Any, Dict, Optional
#
# from openai import OpenAI
#
# from app.config import settings
# from app.domain.exceptions import ConfigError, LLMResponseError
#
#
# logger = logging.getLogger(__name__)
#
#
# @dataclass(frozen=True)
# class LLMResult:
#     raw_text: str
#     parsed_json: Any | None
#
#
# # class LLMService:
# #     """
# #     DashScope OpenAI-compatible client 的薄封装。
# #     只负责“调用+解析+返回”，落盘由 Step/RunContext 负责。
# #     """
# #
# #     def __init__(self) -> None:
# #         if not settings.DASHSCOPE_API_KEY:
# #             raise ConfigError("缺少环境变量 DASHSCOPE_API_KEY（建议写入 .env 或系统环境变量）")
# #         self.client = OpenAI(api_key=settings.DASHSCOPE_API_KEY, base_url=settings.VL_API_URL)
# #
# #     def chat_json(self, *, model: str, prompt: str, extra_body: Optional[Dict[str, Any]] = None) -> LLMResult:
# #         logger.info("llm request", extra={"model": model})
# #         # 合并extra_body，确保联网搜索默认开启
# #         default_extra_body = {"enable_thinking": False, "enable_search": True}
# #         if extra_body:
# #             default_extra_body.update(extra_body)
# #
# #         completion = self.client.chat.completions.create(
# #             model=model,
# #             messages=[{"role": "user", "content": prompt}],
# #             # stream=False,
# #             # extra_body=extra_body or {"enable_thinking": False,  "enable_search": True},
# #             extra_body=default_extra_body,
# #         )
# #         raw_text = completion.choices[0].message.content or ""
# #         parsed = _best_effort_parse_json(raw_text)
# #         return LLMResult(raw_text=raw_text, parsed_json=parsed)
# #
# #     def vl_scenes_from_image(self, *, model: str, image_data_url: str, prompt: str) -> LLMResult:
# #         logger.info("vl request", extra={"model": model})
# #         completion = self.client.chat.completions.create(
# #             model=model,
# #             messages=[
# #                 {
# #                     "role": "user",
# #                     "content": [
# #                         {"type": "image_url", "image_url": {"url": image_data_url}},
# #                         {"type": "text", "text": prompt},
# #                     ],
# #                 }
# #             ],
# #             stream=False,
# #             extra_body={"enable_thinking": False},
# #         )
# #         raw_text = completion.choices[0].message.content or ""
# #         parsed = _best_effort_parse_json(raw_text)
# #         return LLMResult(raw_text=raw_text, parsed_json=parsed)
#
# class LLMService:
#     """修复接口调用逻辑的 LLMService"""
#
#     def __init__(self) -> None:
#         if not settings.DASHSCOPE_API_KEY:
#             raise ConfigError("缺少环境变量 DASHSCOPE_API_KEY")
#         self.client = OpenAI(
#             api_key=settings.DASHSCOPE_API_KEY,
#             base_url=settings.VL_API_URL  # 现在是正确的 https://dashscope.aliyuncs.com/compatible-mode/v1
#         )
#
#     def chat_json(self, *, model: str, prompt: str, extra_body: Optional[Dict[str, Any]] = None) -> LLMResult:
#         logger.info("llm request", extra={"model": model})
#
#         # 1. 配置联网搜索的额外参数（DashScope 兼容模式）
#         default_extra_body = {
#             "enable_search": True,
#             "enable_thinking": True,
#             # "tools": [{"type": "web_search"}, {"type": "web_extractor"}]
#         }
#         if extra_body:
#             default_extra_body.update(extra_body)
#
#         try:
#             # 2. 使用标准 OpenAI Chat 接口（DashScope 兼容模式支持）
#             completion = self.client.chat.completions.create(
#                 model=model,  # 例如 "qwen3.5-plus", "qwen3.5-flash"
#                 messages=[{"role": "user", "content": prompt}],
#                 temperature=0.0,  # 固定温度，提升稳定性
#                 max_tokens=2000,
#                 extra_body=default_extra_body  # DashScope 扩展参数
#             )
#             raw_text = completion.choices[0].message.content or ""
#             logger.info(f"LLM 响应成功，长度: {len(raw_text)}")
#         except Exception as e:
#             logger.warning(f"Chat 接口调用失败，错误: {e}")
#             # 降级逻辑（可选保留）
#             raw_text = ""
#
#         parsed = _best_effort_parse_json(raw_text)
#         return LLMResult(raw_text=raw_text, parsed_json=parsed)
#     def vl_scenes_from_image(self, *, model: str, image_data_url: str, prompt: str) -> LLMResult:
#         logger.info("vl request", extra={"model": model})
#         completion = self.client.chat.completions.create(
#             model=model,
#             messages=[
#                 {
#                     "role": "user",
#                     "content": [
#                         {"type": "image_url", "image_url": {"url": image_data_url}},
#                         {"type": "text", "text": prompt},
#                     ],
#                 }
#             ],
#             stream=False,
#             extra_body={"enable_thinking": False},
#         )
#         raw_text = completion.choices[0].message.content or ""
#         parsed = _best_effort_parse_json(raw_text)
#         return LLMResult(raw_text=raw_text, parsed_json=parsed)
#
#
# def _best_effort_parse_json(raw_text: str) -> Any | None:
#     """优化解析逻辑，兼容更多格式"""
#     s = (raw_text or "").strip()
#     if not s:
#         return None
#
#     # 先尝试直接解析
#     try:
#         return json.loads(s)
#     except Exception:
#         pass
#
#     # 移除markdown代码块（模型常返回```json ... ```）
#     s = re.sub(r"```(?:json)?\n?", "", s)
#     s = re.sub(r"\n?```", "", s)
#
#     # 尝试提取数组/对象
#     for pattern in [r"\[[\s\S]*\]", r"\{[\s\S]*\}"]:
#         m = re.search(pattern, s)
#         if m:
#             try:
#                 return json.loads(m.group())
#             except Exception:
#                 continue
#
#     # 尝试解析纯数值（适配_fetch_single_date_value的返回）
#     try:
#         return float(re.sub(r"[^\d.-]", "", s))
#     except Exception:
#         pass
#
#     return None
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, List, Tuple

from openai import OpenAI, APIError, APIConnectionError, AuthenticationError
from app.config import settings
from app.domain.exceptions import ConfigError, LLMResponseError, VideoTaskError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMResult:
    raw_text: str
    parsed_json: Any | None

# 字幕
@dataclass(frozen=True)
class SubtitleItem:
    """字幕项数据结构"""
    index: int
    start_time: str  # 格式: 00:00:00,000
    end_time: str    # 格式: 00:00:05,000
    text: str

    def to_srt_format(self) -> str:
        """转换为SRT格式字符串"""
        return f"{self.index}\n{self.start_time} --> {self.end_time}\n{self.text}\n"

class LLMService:
    """修复后的LLMService，适配DashScope OpenAI兼容接口"""

    def __init__(self, api_key: str = None, model: str = "qwen3.5-plus") -> None:
        self.api_key = api_key or settings.DASHSCOPE_API_KEY
        self.model = model

        if not self.api_key:
            raise ConfigError("缺少环境变量 DASHSCOPE_API_KEY")

        # 正确的兼容模式Base URL
        self.client = OpenAI(
            api_key=self.api_key,
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
        )

    def chat_json(
            self,
            prompt: str,
            extra_body: Optional[Dict[str, Any]] = None,
            temperature: float = 0.0,
            max_tokens: int = 2000
    ) -> LLMResult:
        """修复后的聊天接口"""
        logger.info("llm request", extra={"model": self.model})

        default_extra_body = {
            "enable_search": True,
            "enable_thinking": True
        }
        if extra_body:
            default_extra_body.update(extra_body)

        try:
            # 使用标准的chat.completions.create接口
            completion = self.client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
                extra_body=default_extra_body
            )
            raw_text = completion.choices[0].message.content or ""
            logger.info(f"LLM响应成功，长度: {len(raw_text)}")

        except AuthenticationError as e:
            logger.error(f"API密钥错误: {e}")
            raise ConfigError("DASHSCOPE_API_KEY无效或过期")
        except APIConnectionError as e:
            logger.error(f"网络连接错误: {e}")
            raw_text = ""
        except APIError as e:
            logger.error(f"LLM API错误: {e}")
            raw_text = ""
        except Exception as e:
            logger.error(f"未知错误: {e}")
            raw_text = ""

        parsed = _best_effort_parse_json(raw_text)
        return LLMResult(raw_text=raw_text, parsed_json=parsed)

    def vl_scenes_from_image(self, *, model: str, image_data_url: str, prompt: str) -> LLMResult:
        """修复后的视觉语言接口"""
        logger.info("vl request", extra={"model": model})

        try:
            completion = self.client.chat.completions.create(
                model=model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": image_data_url}},
                            {"type": "text", "text": prompt},
                        ],
                    }
                ],
                temperature=0.0,
                max_tokens=2000,
                stream=False,
                extra_body={"enable_thinking": False},
            )
            raw_text = completion.choices[0].message.content or ""
        except Exception as e:
            logger.error(f"VL接口调用失败: {e}")
            raw_text = ""

        parsed = _best_effort_parse_json(raw_text)
        return LLMResult(raw_text=raw_text, parsed_json=parsed)

    def vl_extract_video_subtitles(
            self,
            *,
            model: str,
            video_data_url: str,
            prompt: Optional[str] = None,
            max_subtitle_items: int = 100
    ) -> Tuple[LLMResult, str]:
        """
        使用VL模型解析视频并生成SRT格式字幕

        Args:
            model: VL模型名称（如qwen-vl-plus）
            video_data_url: 视频的data URL或可访问的URL
            prompt: 自定义提示词，为空则使用默认提示词
            max_subtitle_items: 最大字幕条目数

        Returns:
            Tuple[LLMResult, str]: (原始LLM结果, SRT格式字幕字符串)
        """
        logger.info("vl video subtitle extraction request", extra={"model": model})

        # 默认提示词，引导模型输出结构化的字幕数据
        default_prompt = f"""
        请分析这个视频，提取其中的语音内容并生成SRT格式的字幕。
        要求：
        1. 输出格式必须是JSON数组，每个元素包含index(序号)、start_time(开始时间，格式00:00:00,000)、end_time(结束时间，格式00:00:05,000)、text(字幕文本)
        2. 时间戳要准确对应语音内容
        3. 字幕文本要准确、简洁
        4. 最多生成{max_subtitle_items}条字幕
        5. 只输出JSON数据，不要有其他解释性文字

        示例输出：
        [
            {{
                "index": 1,
                "start_time": "00:00:00,000",
                "end_time": "00:00:05,000",
                "text": "欢迎使用 FFmpeg 添加字幕"
            }},
            {{
                "index": 2,
                "start_time": "00:00:05,000",
                "end_time": "00:00:10,000",
                "text": "这是 SRT 格式的字幕文件"
            }}
        ]
        """

        final_prompt = prompt or default_prompt

        try:
            # 调用VL模型解析视频
            completion = self.client.chat.completions.create(
                model=model,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "image_url", "image_url": {"url": video_data_url}},  # 支持视频URL
                            {"type": "text", "text": final_prompt},
                        ],
                    }
                ],
                temperature=0.0,
                max_tokens=4000,  # 增加token数以容纳更多字幕
                stream=False,
                extra_body={"enable_thinking": False},
            )

            raw_text = completion.choices[0].message.content or ""
            logger.info(f"视频字幕解析完成，响应长度: {len(raw_text)}")

        except Exception as e:
            logger.error(f"视频字幕解析失败: {e}")
            raw_text = ""

        # 解析JSON结果
        parsed_json = _best_effort_parse_json(raw_text)
        llm_result = LLMResult(raw_text=raw_text, parsed_json=parsed_json)

        # 生成SRT格式字幕
        srt_content = self._generate_srt_from_parsed_data(parsed_json)

        return llm_result, srt_content

    def _generate_srt_from_parsed_data(self, parsed_data: Any) -> str:
        """
        从解析后的JSON数据生成SRT格式内容

        Args:
            parsed_data: 解析后的字幕数据（应为包含字幕项的列表）

        Returns:
            str: SRT格式的字幕内容
        """
        if not isinstance(parsed_data, list):
            logger.warning("解析的字幕数据不是列表格式")
            return ""

        srt_lines = []
        for item in parsed_data:
            try:
                # 验证必要的字段
                if not all(key in item for key in ["index", "start_time", "end_time", "text"]):
                    continue

                # 创建字幕项并转换为SRT格式
                subtitle = SubtitleItem(
                    index=int(item["index"]),
                    start_time=str(item["start_time"]),
                    end_time=str(item["end_time"]),
                    text=str(item["text"]).strip()
                )
                srt_lines.append(subtitle.to_srt_format())

            except (ValueError, TypeError) as e:
                logger.warning(f"无效的字幕项格式: {item}, 错误: {e}")
                continue

        # 合并所有字幕项，确保最后有换行
        srt_content = "\n".join(srt_lines).strip() + "\n"
        return srt_content

    def save_srt_file(self, srt_content: str, file_path: str) -> None:
        """
        保存SRT字幕文件到指定路径

        Args:
            srt_content: SRT格式的字幕内容
            file_path: 保存路径（如: /path/to/subtitles.srt）
        """
        try:
            # 创建目录（如果不存在）
            output_path = Path(file_path)
            output_path.parent.mkdir(parents=True, exist_ok=True)

            # 写入文件
            with open(output_path, 'w', encoding='utf-8') as f:
                f.write(srt_content)

            logger.info(f"SRT字幕文件已保存到: {file_path}")

        except Exception as e:
            logger.error(f"保存SRT文件失败: {e}")
            raise VideoTaskError(f"保存字幕文件失败: {str(e)}")



def _best_effort_parse_json(raw_text: str) -> Any | None:
    """
    兼容模型偶尔输出解释文字：
    - 优先直接 json.loads
    - 失败则用正则截取最外层 [] 或 {} 再 loads
    """
    s = (raw_text or "").strip()
    if not s:
        return None

    # 先尝试直接解析
    try:
        return json.loads(s)
    except Exception:
        pass

    # 移除markdown代码块（模型常返回```json ... ```）
    s = re.sub(r"```(?:json)?\n?", "", s)
    s = re.sub(r"\n?```", "", s)

    # 尝试提取数组/对象
    for pattern in [r"\[[\s\S]*\]", r"\{[\s\S]*\}"]:
        m = re.search(pattern, s)
        if m:
            try:
                return json.loads(m.group())
            except Exception:
                continue

    # 尝试解析纯数值（适配_fetch_single_date_value的返回）
    try:
        return float(re.sub(r"[^\d.-]", "", s))
    except Exception:
        pass

    return None