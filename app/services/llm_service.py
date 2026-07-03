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
from typing import Any, Dict, Optional, List

from openai import OpenAI, APIError, APIConnectionError, AuthenticationError
from app.config import settings
from app.domain.exceptions import ConfigError, LLMResponseError, VideoTaskError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LLMResult:
    raw_text: str
    parsed_json: Any | None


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