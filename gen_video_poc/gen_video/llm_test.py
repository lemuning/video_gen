import asyncio
import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import time
import aiohttp
from openai import OpenAI
from app.config import settings
from app.core.run_context import RunContext
from app.core.steps import Step, StepResult
from app.domain.exceptions import LLMResponseError, VideoTaskError
from app.domain.models import DataPoint, Scene, normalize_scenes
from app.services.llm_service import LLMService, _best_effort_parse_json, LLMResult
from app.services.video_service import WanVideoService
from app.utils.base64_util import build_reference_urls, image_to_base64, local_image_to_data_url
from app.utils.chart_util import generate_chart
from app.utils.video_util import concatenate_videos

logger = logging.getLogger(__name__)


# =============================
# Step 1: 从LLM拉取数据
# =============================
@dataclass(frozen=True)
class FetchDataInput:
    topic: str
    time_range: str


@dataclass(frozen=True)
class FetchDataOutput:
    data_points: List[DataPoint]
    raw_response: str


# class FetchDataStep(Step[FetchDataInput, FetchDataOutput]):
#     name = "fetch_data"
#
#     def __init__(self, llm_service: LLMService):
#         self.llm_service = llm_service
#
#     def _parse_topic_and_granularity(self, topic: str, time_range: str) -> Dict[str, Any]:
#         """
#         第一步：解析主题和时间粒度（保持原有逻辑）
#         """
#         prompt = f"""
#         任务：请解析以下内容：
#         1. 主题：{topic}
#         2. 时间范围：{time_range}
#         请输出标准的主题（topic）和时间粒度（granularity）：
#         - 粒度选择规则（优先级从高到低）：
#             - 若时间范围≤7天：返回按【天】粒度的数据（每天1条）
#             - 若时间范围≤30天：返回按【天】粒度的数据（每天1条）
#             - 若时间范围≤3个月：返回按【周】粒度的数据（每周1条）
#             - 若时间范围≤1年：返回按【月】粒度的数据（每月1条）
#             - 若时间范围>1年：返回按【年】粒度的数据（每年1条）
#         输出格式为JSON：
#         {{"topic": "标准主题", "granularity": "粒度"}}
#         """
#
#         try:
#             llm_result: LLMResult = self.llm_service.chat_json(
#                 model="qwen3.5-flash",
#                 prompt=prompt,
#                 extra_body={"enable_search": True, "enable_thinking": True}
#             )
#
#             logger.info(f"解析请求输入: {prompt}")
#             logger.info(f"LLM解析结果: {llm_result.raw_text}")
#
#             parsed_json = llm_result.parsed_json
#             if parsed_json and isinstance(parsed_json, dict):
#                 logger.info(f"成功解析出主题和粒度: {parsed_json}")
#                 return parsed_json
#             else:
#                 logger.error(f"无法解析数据，返回内容：{llm_result.raw_text[:200]}")
#                 return {"topic": topic, "granularity": "day"}
#
#         except Exception as e:
#             logger.error(f"解析主题/粒度发生错误: {str(e)}")
#             return {"topic": topic, "granularity": "day"}
#
#     def _generate_time_series(self, topic: str, time_range: str, granularity: str) -> List[str]:
#         """
#         第二步：生成对应粒度的完整时间序列列表（仅日期，无value）
#         """
#         prompt = f"""
#         任务：生成{topic}在{time_range}内按{granularity}粒度的完整时间序列日期列表
#         规则：
#         1. 严格按照{granularity}粒度生成，覆盖整个时间范围，无缺失
#         2. 日期格式：
#            - 天粒度：YYYY-MM-DD
#            - 周粒度：YYYY-MM-DD（周结束日）
#            - 月粒度：YYYY-MM
#            - 年粒度：YYYY
#         3. 仅返回JSON数组格式的日期列表，无其他文字
#         例如：
#         - 天粒度（2026-02-21到2026-02-28）：["2026-02-21", "2026-02-22", ..., "2026-02-28"]
#         - 周粒度（2026-02-01到2026-02-28）：["2026-02-04", "2026-02-11", "2026-02-18", "2026-02-25"]
#         """
#
#         try:
#             llm_result: LLMResult = self.llm_service.chat_json(
#                 model="qwen3.5-flash",
#                 prompt=prompt,
#                 extra_body={"enable_search": True}
#             )
#
#             logger.info(f"生成时间序列prompt: {prompt}")
#             logger.info(f"时间序列生成结果: {llm_result.raw_text}")
#
#             parsed_json = llm_result.parsed_json
#             if parsed_json and isinstance(parsed_json, list) and all(isinstance(d, str) for d in parsed_json):
#                 logger.info(f"成功生成{granularity}粒度时间序列，共{len(parsed_json)}个日期")
#                 return parsed_json
#             else:
#                 logger.error(f"时间序列格式错误，返回内容：{llm_result.raw_text[:200]}")
#                 # 降级处理：手动拆分时间范围生成默认日期列表
#                 return self._split_time_range_to_list(time_range, granularity)
#
#         except Exception as e:
#             logger.error(f"生成时间序列发生错误: {str(e)}")
#             return self._split_time_range_to_list(time_range, granularity)
#
#     def _split_time_range_to_list(self, time_range: str, granularity: str) -> List[str]:
#         """
#         降级方案：手动拆分时间范围生成日期列表（备用）
#         """
#         try:
#             start_end = re.split(r'到|至|-', time_range)
#             if len(start_end) < 2:
#                 return []
#
#             start = start_end[0].strip()
#             end = start_end[1].strip()
#
#             # 简化处理：返回起始和结束日期（实际场景可替换为日期库生成）
#             logger.warning(f"使用降级方案生成时间序列，粒度：{granularity}")
#             if granularity == "day":
#                 # 这里可替换为实际的日期生成逻辑
#                 return [start, end]
#             elif granularity == "week":
#                 return [f"{start[:7]}-04", f"{start[:7]}-11", f"{start[:7]}-18", f"{start[:7]}-25"]
#             elif granularity == "month":
#                 return [start[:7], end[:7]]
#             elif granularity == "year":
#                 return [start[:4], end[:4]]
#             else:
#                 return [start, end]
#         except Exception as e:
#             logger.error(f"降级方案生成时间序列失败: {str(e)}")
#             return []
#
#     def _fetch_single_date_value(self, topic: str, date: str, granularity: str) -> float:
#         """
#         第三步：单独获取每个日期的具体数值（联网搜索），并加入重试机制
#         """
#         prompt = f"""
#         任务：通过联网搜索获取{topic}在{date}的精准数值
#         规则：
#         1. 必须使用联网搜索获取真实数据，禁止虚构
#         2. 仅返回保留1位小数的数值，无其他文字
#         3. 若无数据，返回前一个时间单位的数值（或0）
#         4. 输出格式（仅返回JSON数组，无任何解释文字）：
#            [{{"date": "YYYY-MM-DD", "value": 数值}}, ...]
#            - date字段：天粒度用"YYYY-MM-DD"，周粒度用"YYYY-MM-DD"（周结束日），月粒度用"YYYY-MM"
#            - value字段：保留1位小数的浮动数（金价保留1位小数，其他指标按需）
#         5. 异常处理：
#            - 若某一天无数据，使用前一天的有效数据填充
#            - 若整个时间范围无数据，返回空数组[]
#         """
#
#         retry_attempts = 1  # 重试次数
#         last_exception = None  # 保存最后的异常
#
#         for attempt in range(retry_attempts):
#             try:
#                 llm_result: LLMResult = self.llm_service.chat_json(
#                     model="qwen3.5-plus",
#                     prompt=prompt,
#                     # extra_body={"enable_search": True, "enable_thinking": True}
#                 )
#
#                 logger.info(f"获取{date}数据prompt: {prompt}")
#                 logger.info(f"{date}数据响应: {llm_result.raw_text}")
#
#                 # 提取数值
#                 value_str = llm_result.raw_text.strip()
#                 # 清理非数字字符（保留小数点和负号），并判断是否可以转换为浮动数值
#                 value_str = re.sub(r'[^\d.-]', '', value_str)
#
#                 # 如果value_str包含有效数字，转换为浮动数值
#                 if value_str and value_str.replace('.', '', 1).isdigit():
#                     value = round(float(value_str), 1)
#                     logger.info(f"成功获取{topic}在{date}的数值: {value}")
#                     return value
#                 else:
#                     logger.warning(f"{date}无有效数值，返回0")
#                     return 0.0
#
#             except Exception as e:
#                 logger.error(f"获取{date}数值失败: {str(e)}")
#                 last_exception = e
#                 time.sleep(2)  # 等待2秒后重试
#
#         # 如果重试全部失败，记录最后一次错误并返回默认值0
#         logger.error(f"获取{date}数值失败，已尝试{retry_attempts}次，错误：{str(last_exception)}")
#         return 0.0
#
#     def _fetch_data_by_granularity(self, topic: str, time_range: str, granularity: str) -> List[Dict[str, Any]]:
#         """
#         重构：分步获取数据 - 先生成时间序列，再逐个获取value
#         """
#         # 1. 生成完整的时间序列（仅日期）
#         date_list = self._generate_time_series(topic, time_range, granularity)
#         if not date_list:
#             logger.error("未能生成有效时间序列")
#             return []
#
#         # 2. 逐个获取每个日期的value值
#         result_data = []
#         prev_value = 0.0  # 记录前一个有效值，用于填充缺失数据
#
#         for date in date_list:
#             # 获取当前日期的value
#             current_value = self._fetch_single_date_value(topic, date, granularity)
#
#             # 应用缺失值填充规则
#             if current_value == 0.0 and prev_value != 0.0:
#                 current_value = prev_value
#                 logger.warning(f"{date}无数据，使用前一个值填充: {prev_value}")
#
#             # 保存有效值
#             if current_value >= 0:
#                 result_data.append({
#                     "date": date,
#                     "value": current_value
#                 })
#                 prev_value = current_value  # 更新前一个有效值
#
#         logger.info(f"完成{granularity}粒度数据获取，共{len(result_data)}个数据点")
#         return result_data
#
#     def _split_time_range(self, time_range: str, granularity: str) -> (str, str):
#         """
#         辅助方法：拆分时间范围为起始和结束日期
#         """
#         split_pattern = re.compile(r'到|至|-')
#         parts = split_pattern.split(time_range)
#         if len(parts) >= 2:
#             return parts[0].strip(), parts[1].strip()
#         return time_range, time_range
#
#     def _run(self, ctx: RunContext, step_input: FetchDataInput) -> FetchDataOutput:
#         # 第一步：解析主题和时间粒度
#         parsed_info = self._parse_topic_and_granularity(step_input.topic, step_input.time_range)
#         standard_topic = parsed_info.get("topic", step_input.topic)
#         granularity = parsed_info.get("granularity", "day")
#         logger.info(f"解析结果：标准主题={standard_topic}，时间粒度={granularity}")
#
#         # 第二步：分步获取完整数据（先时间序列，再逐个value）
#         raw_data = self._fetch_data_by_granularity(standard_topic, step_input.time_range, granularity)
#
#         # 记录原始响应
#         raw_text = json.dumps(raw_data, ensure_ascii=False) if raw_data else "[]"
#         ctx.save_text("step1_fetch_data_raw.txt", raw_text)
#         ctx.record_event({
#             "type": "fetch_data",
#             "model": "qwen3.5-plus",
#             "granularity": granularity,
#             "raw_length": len(raw_text),
#             "date_count": len(raw_data)
#         })
#
#         # 数据验证
#         if not raw_data or not isinstance(raw_data, list):
#             raise LLMResponseError(f"无法解析数据，期望JSON数组，实际: {raw_text[:200]}")
#
#         # 数据清洗和验证
#         data_points = []
#         for item in raw_data:
#             try:
#                 date = str(item.get("date", "")).strip()
#                 value = float(item.get("value", 0))
#                 if date and value >= 0:
#                     data_points.append(DataPoint(date=date, value=value))
#             except (ValueError, TypeError) as e:
#                 logger.warning(f"无效数据项，跳过: {item}, 错误: {e}")
#                 continue
#
#         if not data_points:
#             raise LLMResponseError(f"未获取到有效数据点，原始响应: {raw_text[:200]}")
#
#         # 保存最终数据
#         ctx.save_json("step1_fetch_data.json", [{"date": dp.date, "value": dp.value} for dp in data_points])
#         logger.info("数据拉取完成", extra={"count": len(data_points), "granularity": granularity})
#
#         return FetchDataOutput(data_points=data_points, raw_response=raw_text)
# class FetchDataStep(Step):
#     name = "fetch_data"
#
#     def __init__(self, llm_service: LLMService):
#         # super().__init__(self.name)
#         self.llm_service = llm_service
#
#     def _parse_topic_and_granularity(self, topic: str, time_range: str) -> Dict[str, Any]:
#         prompt = f"""
#         任务：解析主题和时间粒度，仅返回JSON格式结果，无其他文字。
#         主题：{topic}
#         时间范围：{time_range}
#         粒度规则：
#         - ≤7天/≤30天 → day
#         - ≤3个月 → week
#         - ≤1年 → month
#         - >1年 → year
#         输出格式：{{"topic": "标准主题", "granularity": "粒度"}}
#         """
#
#         try:
#             llm_result: LLMResult = self.llm_service.chat_json(
#                 model="qwen3.5-flash",
#                 prompt=prompt,
#                 # extra_body={"enable_search": False}  # 解析粒度无需联网
#             )
#
#             parsed_json = llm_result.parsed_json
#             if parsed_json and isinstance(parsed_json, dict):
#                 return parsed_json
#             else:
#                 logger.error(f"解析失败: {llm_result.raw_text[:200]}")
#                 return {"topic": topic, "granularity": "day"}
#
#         except Exception as e:
#             logger.error(f"解析主题失败: {str(e)}")
#             return {"topic": topic, "granularity": "day"}
#
#     def _generate_time_series(self, topic: str, time_range: str, granularity: str) -> List[str]:
#         prompt = f"""
#         任务：生成{time_range}内按{granularity}粒度的完整日期列表，仅返回JSON数组，无其他文字。
#         日期格式：
#         - day: YYYY-MM-DD
#         - week: YYYY-MM-DD（周结束日）
#         - month: YYYY-MM
#         - year: YYYY
#         示例：["2026-02-21", "2026-02-22"]
#         """
#
#         try:
#             llm_result: LLMResult = self.llm_service.chat_json(
#                 model="qwen3.5-plus",
#                 prompt=prompt,
#                 extra_body={"enable_search": False}  # 生成日期无需联网
#             )
#
#             parsed_json = llm_result.parsed_json
#             if parsed_json and isinstance(parsed_json, list) and all(isinstance(d, str) for d in parsed_json):
#                 return parsed_json
#             else:
#                 logger.error(f"生成时间序列失败: {llm_result.raw_text[:200]}")
#                 return self._split_time_range_to_list(time_range, granularity)
#
#         except Exception as e:
#             logger.error(f"生成时间序列异常: {str(e)}")
#             return self._split_time_range_to_list(time_range, granularity)
#
#     def _split_time_range_to_list(self, time_range: str, granularity: str) -> List[str]:
#         """优化降级方案，使用日期库生成真实日期（需先安装：pip install python-dateutil）"""
#         try:
#             from dateutil import rrule
#             from datetime import datetime
#
#             # 解析起始/结束日期
#             start_end = re.split(r'到|至|-', time_range)
#             if len(start_end) < 2:
#                 return []
#
#             # 简化日期解析（实际项目可优化）
#             start_str = start_end[0].strip()
#             end_str = start_end[1].strip()
#
#             # 兼容不同日期格式
#             def parse_date(s):
#                 for fmt in ["%Y-%m-%d", "%Y-%m", "%Y"]:
#                     try:
#                         return datetime.strptime(s, fmt)
#                     except:
#                         continue
#                 return None
#
#             start = parse_date(start_str)
#             end = parse_date(end_str)
#
#             if not start or not end:
#                 return []
#
#             # 按粒度生成日期
#             date_list = []
#             if granularity == "day":
#                 dates = rrule.rrule(rrule.DAILY, dtstart=start, until=end)
#                 date_list = [d.strftime("%Y-%m-%d") for d in dates]
#             elif granularity == "week":
#                 dates = rrule.rrule(rrule.WEEKLY, dtstart=start, until=end)
#                 date_list = [d.strftime("%Y-%m-%d") for d in dates]
#             elif granularity == "month":
#                 dates = rrule.rrule(rrule.MONTHLY, dtstart=start, until=end)
#                 date_list = [d.strftime("%Y-%m") for d in dates]
#             elif granularity == "year":
#                 dates = rrule.rrule(rrule.YEARLY, dtstart=start, until=end)
#                 date_list = [d.strftime("%Y") for d in dates]
#
#             return date_list
#         except Exception as e:
#             logger.error(f"降级生成日期失败: {str(e)}")
#             return [start_str, end_str]
#
#     def _fetch_single_date_value(self, topic: str, date: str, granularity: str) -> float:
#         """修复Prompt和解析逻辑，启用真正的联网搜索"""
#         prompt = f"""
#         必须使用web_search工具获取真实数据！
#         任务：获取{topic}在{date}的精准数值（保留1位小数）。
#         规则：
#         1. 仅返回JSON格式结果，无任何解释文字；
#         2. 无数据则返回前一个时间单位的值，无前置值则返回0；
#         3. 输出格式：{{"value": 数值}}。
#         """
#
#         retry_attempts = 3  # 增加重试次数
#         last_exception = None
#
#         for attempt in range(retry_attempts):
#             try:
#                 llm_result: LLMResult = self.llm_service.chat_json(
#                     model="qwen3.5-plus",
#                     prompt=prompt,
#                     extra_body={
#                         "enable_search": True,
#                         "enable_thinking": True,
#                         # "tools": [{"type": "web_search"}, {"type": "web_extractor"}]
#                     }
#                 )
#
#                 # 解析数值（兼容纯数值/JSON格式）
#                 parsed = llm_result.parsed_json
#                 if isinstance(parsed, dict) and "value" in parsed:
#                     value = round(float(parsed["value"]), 1)
#                 elif isinstance(parsed, (int, float)):
#                     value = round(float(parsed), 1)
#                 else:
#                     # 从原始文本提取数值
#                     value_match = re.search(r'(\d+\.?\d*)', llm_result.raw_text)
#                     value = round(float(value_match.group(1)), 1) if value_match else 0.0
#
#                 logger.info(f"成功获取{date}数据: {value}")
#                 return value
#
#             except Exception as e:
#                 logger.error(f"获取{date}数据失败（第{attempt + 1}次）: {str(e)}")
#                 last_exception = e
#                 time.sleep(2)  # 重试间隔
#
#         logger.error(f"获取{date}数据最终失败: {str(last_exception)}")
#         return 0.0
#
#     def _fetch_data_by_granularity(self, topic: str, time_range: str, granularity: str) -> List[Dict[str, Any]]:
#         date_list = self._generate_time_series(topic, time_range, granularity)
#         if not date_list:
#             logger.error("无有效日期列表")
#             return []
#
#         result_data = []
#         prev_value = 0.0
#
#         for date in date_list:
#             current_value = self._fetch_single_date_value(topic, date, granularity)
#
#             # 缺失值填充
#             if current_value == 0.0 and prev_value != 0.0:
#                 current_value = prev_value
#                 logger.warning(f"{date}无数据，使用前置值{prev_value}填充")
#
#             result_data.append({"date": date, "value": current_value})
#             prev_value = current_value  # 更新前置值
#
#         return result_data
#
#     def _run(self, ctx: RunContext, step_input: FetchDataInput) -> FetchDataOutput:
#         # 解析主题和粒度
#         parsed_info = self._parse_topic_and_granularity(step_input.topic, step_input.time_range)
#         standard_topic = parsed_info.get("topic", step_input.topic)
#         granularity = parsed_info.get("granularity", "day")
#
#         # 获取数据
#         raw_data = self._fetch_data_by_granularity(standard_topic, step_input.time_range, granularity)
#
#         # 保存和验证数据
#         raw_text = json.dumps(raw_data, ensure_ascii=False)
#         ctx.save_text("step1_fetch_data_raw.txt", raw_text)
#         ctx.record_event({
#             "type": "fetch_data",
#             "model": "qwen3.5-plus",
#             "granularity": granularity,
#             "raw_length": len(raw_text),
#             "date_count": len(raw_data)
#         })
#
#         if not raw_data:
#             raise LLMResponseError("未获取到任何数据")
#
#         # 转换为DataPoint
#         data_points = []
#         for item in raw_data:
#             try:
#                 date = str(item.get("date", "")).strip()
#                 value = float(item.get("value", 0))
#                 if date:
#                     data_points.append(DataPoint(date=date, value=value))
#             except Exception as e:
#                 logger.warning(f"跳过无效数据: {item}, 错误: {e}")
#                 continue
#
#         if not data_points:
#             raise LLMResponseError("无有效数据点")
#
#         ctx.save_json("step1_fetch_data.json", [{"date": dp.date, "value": dp.value} for dp in data_points])
#         logger.info(f"数据拉取完成，共{len(data_points)}个数据点")
#
#         return FetchDataOutput(data_points=data_points, raw_response=raw_text)
class TopicTimeRangeParser:
    def __init__(self, llm_service: LLMService):
        self.llm_service = llm_service

    def parse_topic_and_time_range(self, topic: str, time_range: str) -> Dict[str, Any]:
        """
        利用LLM解析用户输入的 topic 和 time_range，返回标准的 topic 和粒度信息。
        """
        prompt = f"""
        任务：请解析以下内容：
        1. 主题：{topic}
        2. 时间范围：{time_range}
        请输出标准的主题（topic）和时间粒度（granularity）：
        - 粒度选择规则（优先级从高到低）：
            - 若时间范围≤7天：返回按【天】粒度的数据（每天1条）
            - 若时间范围≤30天：返回按【天】粒度的数据（每天1条）
            - 若时间范围≤3个月：返回按【周】粒度的数据（每周1条）
            - 若时间范围≤1年：返回按【月】粒度的数据（每月1条）
            - 若时间范围>1年：返回按【年】粒度的数据（每年1条）
        输出格式为JSON：
        {{"topic": "标准主题", "granularity": "粒度"}}
        """

        try:
            # 调用LLM进行解析
            client = OpenAI(api_key="sk-f052e58d676a4b81a23aaee8ea4a3c27",
                            base_url="https://dashscope.aliyuncs.com/api/v2/apps/protocols/compatible-mode/v1")
            response = client.responses.create(
                model="qwen3.5-flash",  # 使用适合的模型
                input=prompt,
                extra_body={"enable_search": True, "enable_thinking": True}
            )

            logger.info(f"解析请求输入: {prompt}")
            logger.info(f"LLM解析结果: {response.output_text}")

            # 尝试解析返回的JSON数据
            parsed_json = _best_effort_parse_json(response.output_text)
            if parsed_json and isinstance(parsed_json, dict):
                logger.info(f"成功解析出主题和粒度: {parsed_json}")
                return parsed_json
            else:
                logger.error(f"无法解析数据，返回内容：{response.output_text[:200]}")
                return {"topic": topic, "granularity": "day"}  # 默认按天粒度返回

        except Exception as e:
            logger.error(f"发生错误: {str(e)}")
            return {"topic": topic, "granularity": "day"}  # 默认按天粒度返回


class FetchDataStep:
    def __init__(self, llm_service: LLMService):
        self.llm_service = llm_service

    def run(self, ctx: Any, input_data: FetchDataInput) -> Any:
        """
        对外暴露的统一运行方法，返回包含output属性的对象（符合示例调用方式）
        """
        # 解析主题和时间粒度
        parsed_info = TopicTimeRangeParser(self.llm_service).parse_topic_and_time_range(
            input_data.topic, input_data.time_range
        )
        granularity = parsed_info.get("granularity", "day")

        # 获取原始数据和原始响应
        data_points, raw_response = self.fetch_data_by_granularity(
            input_data.topic, input_data.time_range, granularity
        )

        # 封装为FetchDataOutput
        output = FetchDataOutput(
            data_points=data_points,
            raw_response=raw_response
        )

        # 返回包含output属性的对象（模拟示例中的调用返回结构）
        class StepResult:
            def __init__(self, output):
                self.output = output

        return StepResult(output)

    def fetch_data_by_granularity(self, topic: str, time_range: str, granularity: str) -> (List[DataPoint], str):
        """
        按照指定的时间粒度（天、周、月等）进行联网搜索获取数据。
        返回：(DataPoint列表, 原始响应文本)
        """
        # 分割时间范围
        start_date, end_date = self.split_time_range(time_range, granularity)

        # 请求的 prompt 模板
        prompt = f"""
        任务：通过联网搜索获取{topic}在{time_range}内的精准数据，并返回每个时间单位的数据（按{granularity}粒度）。请返回完整的时间序列。
        1. 数据格式：JSON数组，每个元素包含 "date" 和 "value" 字段。
        2. 若某一时间单位没有数据，返回前一天的数据。
        3. 若无数据，返回空数组[]。
        """

        # 使用 OpenAI 客户端进行请求
        client = OpenAI(api_key="sk-f052e58d676a4b81a23aaee8ea4a3c27",
                        base_url="https://dashscope.aliyuncs.com/api/v2/apps/protocols/compatible-mode/v1")
        extra_body = {"enable_search": True, "enable_thinking": True,
                      "tools": [{"type": "web_search"}, {"type": "web_extractor"}]}
        raw_response = ""
        data_points = []

        try:
            # 执行请求
            response = client.responses.create(
                model="qwen3.5-plus",  # 使用合适的模型
                input=prompt,
                extra_body=extra_body
            )

            raw_response = response.output_text or ""

            logger.info(f"请求的输入: {prompt}")
            logger.info(f"模型响应原始文本: {raw_response}")

            parsed_json = _best_effort_parse_json(raw_response)
            if parsed_json and isinstance(parsed_json, list):
                logger.info(f"成功获取到数据: {parsed_json}")
                # 将原始字典列表转换为DataPoint对象列表
                data_points = [DataPoint(date=item.get("date", ""), value=item.get("value", 0)) for item in parsed_json]
            else:
                logger.error(f"无法解析数据，返回内容：{raw_response[:200]}")

        except Exception as e:
            logger.error(f"发生错误: {str(e)}")
            raw_response = str(e)

        return data_points, raw_response

    def split_time_range(self, time_range: str, granularity: str) -> (str, str):
        """
        根据粒度拆分时间范围。
        """
        # 增加异常处理，避免拆分失败
        try:
            start_date, end_date = time_range.split("到")
            return start_date.strip(), end_date.strip()
        except ValueError:
            logger.warning(f"时间范围格式错误，无法拆分：{time_range}")
            return "", ""

# class FetchDataStep(Step[FetchDataInput, FetchDataOutput]):
#     name = "fetch_data"
#
#     def __init__(self, llm_service: LLMService):
#         self.llm_service = llm_service
#
#     def _run(self, ctx: RunContext, step_input: FetchDataInput) -> FetchDataOutput:
#         # 优化prompt，明确要求使用联网搜索获取准确数据
#         prompt = f"""
#                     任务：通过联网搜索获取{step_input.topic}在{step_input.time_range}内的精准数据，并返回完整时间序列。
#                     严格遵循以下规则：
#                     1. 必须使用联网搜索获取真实、最新数据，禁止虚构或估算数据
#                     2. 时间粒度选择规则（优先级从高到低）：
#                        - 若时间范围≤7天：返回按【天】粒度的完整数据（每天1条）
#                        - 若时间范围≤30天：返回按【天】粒度的完整数据（每天1条）
#                        - 若时间范围≤3个月：返回按【周】粒度的完整数据（每周1条）
#                        - 若时间范围≤1年：返回按【月】粒度的完整数据（每月条）
#                        - 若时间范围>1年：返回按【年】粒度的完整数据（每年1条）
#                     3. 数据完整性要求：
#                        - 覆盖输入时间范围的每一个时间单位（天/周/月），不允许缺失中间数据
#                        - 例如输入"2026-02-24到2026-02-27"（4天），必须返回24/25/26/27日各1条数据
#                     4. 输出格式（仅返回JSON数组，无任何解释文字）：
#                        [{{"date": "YYYY-MM-DD", "value": 数值}}, ...]
#                        - date字段：天粒度用"YYYY-MM-DD"，周粒度用"YYYY-MM-DD"（周结束日），月粒度用"YYYY-MM"
#                        - value字段：保留1位小数的浮点数（金价保留1位小数，其他指标按需）
#                     5. 异常处理：
#                        - 若某一天无数据，使用前一天的有效数据填充
#                        - 若整个时间范围无数据，返回空数组[]
#                     """
#         # 这里强制使用 qwen-max，并开启联网搜索
#         model = "qwen-max"
#         result = self.llm_service.chat_json(
#             model=model,
#             prompt=prompt,
#             extra_body={"enable_search": True}  # 显式开启联网搜索
#         )
#         print(result)
#         ctx.save_text("step1_fetch_data_raw.txt", result.raw_text)
#         ctx.record_event({"type": "fetch_data", "model": model, "raw_length": len(result.raw_text)})
#
#         if not result.parsed_json or not isinstance(result.parsed_json, list):
#             raise LLMResponseError(f"无法解析数据，期望JSON数组，实际: {result.raw_text[:200]}")
#
#         # 数据清洗和验证
#         data_points = []
#         for item in result.parsed_json:
#             try:
#                 date = str(item.get("date", "")).strip()
#                 value = float(item.get("value", 0))
#                 if date and value >= 0:  # 基础数据验证
#                     data_points.append(DataPoint(date=date, value=value))
#             except (ValueError, TypeError) as e:
#                 logger.warning(f"无效数据项，跳过: {item}, 错误: {e}")
#                 continue
#
#         if not data_points:
#             raise LLMResponseError(f"未获取到有效数据点，原始响应: {result.raw_text[:200]}")
#
#         ctx.save_json("step1_fetch_data.json", [{"date": dp.date, "value": dp.value} for dp in data_points])
#         logger.info("数据拉取完成", extra={"count": len(data_points)})
#
#         return FetchDataOutput(data_points=data_points, raw_response=result.raw_text)


# =============================
# Step 2: 生成图表
# =============================
@dataclass(frozen=True)
class GenerateChartInput:
    data_points: List[DataPoint]


@dataclass(frozen=True)
class GenerateChartOutput:
    chart_path: str


class GenerateChartStep(Step[GenerateChartInput, GenerateChartOutput]):
    name = "generate_chart"

    def _run(self, ctx: RunContext, step_input: GenerateChartInput) -> GenerateChartOutput:
        chart_path = ctx.artifact_path("step2_chart.png")
        generate_chart(step_input.data_points, chart_path)
        ctx.record_event({"type": "chart_generated", "path": chart_path})
        return GenerateChartOutput(chart_path=chart_path)


# =============================
# Step 3: VL分镜
# =============================
@dataclass(frozen=True)
class GenerateScenesInput:
    chart_image_path: str


@dataclass(frozen=True)
class GenerateScenesOutput:
    scenes: List[Scene]
    raw_response: str


class GenerateScenesStep(Step[GenerateScenesInput, GenerateScenesOutput]):
    name = "generate_scenes"

    def __init__(self, llm_service: LLMService):
        self.llm_service = llm_service

    def _run(self, ctx: RunContext, step_input: GenerateScenesInput) -> GenerateScenesOutput:
        image_data_url = local_image_to_data_url(step_input.chart_image_path)

        prompt = """
你是一名专业数据分析数字人视频脚本编导。

请对该图表进行讲解，并按视频分镜输出。

严格要求：

1️ 每段口播控制在 60-75 字之间
2️ 每段必须独立完整
3️ 不允许超出 80 字
4️ 输出 JSON 数组格式：
[
  {
    "scene": 1,
    "text": "口播文本"
  }
]

只输出JSON
"""
        result = self.llm_service.vl_scenes_from_image(
            model=settings.MODEL_VL,
            image_data_url=image_data_url,
            prompt=prompt,
        )

        ctx.save_text("step3_scenes_raw.txt", result.raw_text)
        ctx.record_event({"type": "scenes_generated", "raw_length": len(result.raw_text)})

        if not result.parsed_json:
            raise LLMResponseError(f"无法解析分镜JSON: {result.raw_text[:200]}")

        scenes = normalize_scenes(result.parsed_json)
        ctx.save_json(
            "step3_scenes.json",
            [{"scene": s.scene, "text": s.text} for s in scenes],
        )

        logger.info("分镜生成完成", extra={"count": len(scenes)})
        return GenerateScenesOutput(scenes=scenes, raw_response=result.raw_text)


# =============================
# Step 4: I2V生成基准视频
# =============================
@dataclass(frozen=True)
class GenerateI2VInput:
    scene: Scene
    chart_image_path: str


@dataclass(frozen=True)
class GenerateI2VOutput:
    local_video_path: str
    video_url: str
    task_id: str


class GenerateI2VStep(Step[GenerateI2VInput, GenerateI2VOutput]):
    name = "generate_i2v"

    def __init__(self, video_service: WanVideoService):
        self.video_service = video_service

    async def _run_async(self, ctx: RunContext, step_input: GenerateI2VInput) -> GenerateI2VOutput:
        image_base64 = image_to_base64(step_input.chart_image_path)
        payload = self.video_service.build_i2v_payload(text=step_input.scene.text, image_base64=image_base64)

        ctx.save_json("step4_i2v_payload.json", payload)
        ctx.record_event({"type": "i2v_submit", "scene": step_input.scene.scene})

        async with aiohttp.ClientSession() as session:
            task_id = await self.video_service.submit(session, payload)
            ctx.record_event({"type": "i2v_task_id", "task_id": task_id})

            video_url = await self.video_service.poll_video_url(session, task_id)
            ctx.record_event({"type": "i2v_succeeded", "video_url": video_url})

            video_bytes = await self.video_service.download(session, video_url)
            local_path = ctx.artifact_path(f"step4_i2v_segment_{step_input.scene.scene}.mp4")
            ctx.save_bytes(f"step4_i2v_segment_{step_input.scene.scene}.mp4", video_bytes)

            logger.info("I2V视频生成完成", extra={"scene": step_input.scene.scene, "path": local_path})
            return GenerateI2VOutput(
                local_video_path=local_path,
                video_url=video_url,
                task_id=task_id,
            )

    def _run(self, ctx: RunContext, step_input: GenerateI2VInput) -> GenerateI2VOutput:
        return asyncio.run(self._run_async(ctx, step_input))


# =============================
# Step 5: 构建reference_urls
# =============================
@dataclass(frozen=True)
class BuildReferenceUrlsInput:
    first_video_url: str
    chart_image_path: str
    avatar_image_path: Optional[str]


@dataclass(frozen=True)
class BuildReferenceUrlsOutput:
    reference_urls: List[str]


class BuildReferenceUrlsStep(Step[BuildReferenceUrlsInput, BuildReferenceUrlsOutput]):
    name = "build_reference_urls"

    def _run(self, ctx: RunContext, step_input: BuildReferenceUrlsInput) -> BuildReferenceUrlsOutput:
        reference_urls = build_reference_urls(
            video_url=step_input.first_video_url,
            chart_image_path=step_input.chart_image_path,
            avatar_image_path=step_input.avatar_image_path,
        )

        ctx.save_json("step5_reference_urls.json", reference_urls)
        ctx.record_event({"type": "reference_urls_built", "count": len(reference_urls)})

        logger.info("参考素材列表构建完成", extra={"count": len(reference_urls)})
        return BuildReferenceUrlsOutput(reference_urls=reference_urls)


# =============================
# Step 6: R2V批量生成
# =============================
@dataclass(frozen=True)
class GenerateR2VInput:
    scenes: List[Scene]
    reference_urls: List[str]


@dataclass(frozen=True)
class GenerateR2VOutput:
    segment_paths: List[str]
    segment_urls: List[str]


class GenerateR2VStep(Step[GenerateR2VInput, GenerateR2VOutput]):
    name = "generate_r2v"

    def __init__(self, video_service: WanVideoService):
        self.video_service = video_service

    async def _generate_one(
        self, ctx: RunContext, session: aiohttp.ClientSession, scene: Scene, reference_urls: List[str], index: int
    ) -> tuple[str, str]:
        payload = self.video_service.build_r2v_payload(text=scene.text, reference_urls=reference_urls)
        ctx.save_json(f"step6_r2v_payload_{index}.json", payload)
        ctx.record_event({"type": "r2v_submit", "scene": scene.scene, "index": index})

        task_id = await self.video_service.submit(session, payload)
        ctx.record_event({"type": "r2v_task_id", "task_id": task_id, "scene": scene.scene})

        video_url = await self.video_service.poll_video_url(session, task_id)
        ctx.record_event({"type": "r2v_succeeded", "video_url": video_url, "scene": scene.scene})

        video_bytes = await self.video_service.download(session, video_url)
        local_path = ctx.artifact_path(f"step6_r2v_segment_{scene.scene}.mp4")
        ctx.save_bytes(f"step6_r2v_segment_{scene.scene}.mp4", video_bytes)

        logger.info("R2V视频生成完成", extra={"scene": scene.scene, "path": local_path})
        return local_path, video_url

    async def _run_async(self, ctx: RunContext, step_input: GenerateR2VInput) -> GenerateR2VOutput:
        async with aiohttp.ClientSession() as session:
            tasks = [
                self._generate_one(ctx, session, scene, step_input.reference_urls, idx)
                for idx, scene in enumerate(step_input.scenes)
            ]
            results = await asyncio.gather(*tasks)

        segment_paths = [r[0] for r in results]
        segment_urls = [r[1] for r in results]

        ctx.record_event({"type": "r2v_batch_complete", "count": len(segment_paths)})
        return GenerateR2VOutput(segment_paths=segment_paths, segment_urls=segment_urls)

    def _run(self, ctx: RunContext, step_input: GenerateR2VInput) -> GenerateR2VOutput:
        return asyncio.run(self._run_async(ctx, step_input))


# =============================
# Step 7: 拼接视频
# =============================
@dataclass(frozen=True)
class ConcatenateVideoInput:
    segment_paths: List[str]


@dataclass(frozen=True)
class ConcatenateVideoOutput:
    final_video_path: str


class ConcatenateVideoStep(Step[ConcatenateVideoInput, ConcatenateVideoOutput]):
    name = "concatenate_video"

    def _run(self, ctx: RunContext, step_input: ConcatenateVideoInput) -> ConcatenateVideoOutput:
        final_path = ctx.artifact_path("step7_final_video.mp4")
        concatenate_videos(step_input.segment_paths, final_path)
        ctx.record_event({"type": "video_concatenated", "path": final_path, "segment_count": len(step_input.segment_paths)})
        logger.info("视频拼接完成", extra={"path": final_path})
        return ConcatenateVideoOutput(final_video_path=final_path)
