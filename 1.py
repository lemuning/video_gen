# import logging
# import re
# from typing import List, Dict, Any
# from app.services.llm_service import LLMService, _best_effort_parse_json
# from openai import OpenAI
# import os
#
# # 配置日志
# logging.basicConfig(level=logging.INFO)
# logger = logging.getLogger(__name__)
#
# class TopicTimeRangeParser:
#     def __init__(self, llm_service: LLMService):
#         self.llm_service = llm_service
#
#     def parse_topic_and_time_range(self, topic: str, time_range: str) -> Dict[str, Any]:
#         """
#         利用LLM解析用户输入的 topic 和 time_range，返回标准的 topic 和粒度信息。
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
#             # 调用LLM进行解析
#             client = OpenAI(api_key="sk-f052e58d676a4b81a23aaee8ea4a3c27", base_url="https://dashscope.aliyuncs.com/api/v2/apps/protocols/compatible-mode/v1")
#             response = client.responses.create(
#                 model="qwen3.5-flash",  # 使用适合的模型
#                 input=prompt,
#                 extra_body={"enable_search": True, "enable_thinking": True}
#             )
#
#             logger.info(f"解析请求输入: {prompt}")
#             logger.info(f"LLM解析结果: {response.output_text}")
#
#             # 尝试解析返回的JSON数据
#             parsed_json = _best_effort_parse_json(response.output_text)
#             if parsed_json and isinstance(parsed_json, dict):
#                 logger.info(f"成功解析出主题和粒度: {parsed_json}")
#                 return parsed_json
#             else:
#                 logger.error(f"无法解析数据，返回内容：{response.output_text[:200]}")
#                 return {"topic": topic, "granularity": "day"}  # 默认按天粒度返回
#
#         except Exception as e:
#             logger.error(f"发生错误: {str(e)}")
#             return {"topic": topic, "granularity": "day"}  # 默认按天粒度返回
#
#
# class FetchDataStep:
#     def __init__(self, llm_service: LLMService):
#         self.llm_service = llm_service
#
#     def fetch_data_by_granularity(self, topic: str, time_range: str, granularity: str) -> List[Dict[str, Any]]:
#         """
#         按照指定的时间粒度（天、周、月等）进行联网搜索获取数据。
#         """
#         # 分割时间范围
#         start_date, end_date = self.split_time_range(time_range, granularity)
#
#         # 请求的 prompt 模板
#         prompt = f"""
#         任务：通过联网搜索获取{topic}在{time_range}内的精准数据，并返回每个时间单位的数据（按{granularity}粒度）。请返回完整的时间序列。
#         1. 数据格式：JSON数组，每个元素包含 "date" 和 "value" 字段。
#         2. 若某一时间单位没有数据，返回前一天的数据。
#         3. 若无数据，返回空数组[]。
#         """
#
#         # 使用 OpenAI 客户端进行请求
#         client = OpenAI(api_key="sk-f052e58d676a4b81a23aaee8ea4a3c27", base_url="https://dashscope.aliyuncs.com/api/v2/apps/protocols/compatible-mode/v1")
#         extra_body = {"enable_search": True, "enable_thinking": True, "tools": [{"type": "web_search"}, {"type": "web_extractor"}]}
#
#         try:
#             # 执行请求
#             response = client.responses.create(
#                 model="qwen3.5-plus",  # 使用合适的模型
#                 input=prompt,
#                 extra_body=extra_body
#             )
#
#             logger.info(f"请求的输入: {prompt}")
#             logger.info(f"模型响应原始文本: {response.output_text}")
#
#             parsed_json = _best_effort_parse_json(response.output_text)
#             if parsed_json and isinstance(parsed_json, list):
#                 logger.info(f"成功获取到数据: {parsed_json}")
#                 return parsed_json
#             else:
#                 logger.error(f"无法解析数据，返回内容：{response.output_text[:200]}")
#                 return []
#
#         except Exception as e:
#             logger.error(f"发生错误: {str(e)}")
#             return []
#
#     def split_time_range(self, time_range: str, granularity: str) -> (str, str):
#         """
#         根据粒度拆分时间范围。
#         """
#         # 根据 granularity（天、周、月、年）拆分时间范围
#         if granularity == "day":
#             return time_range.split("到")  # 假设时间范围格式为 "2026-02-01到2026-02-28"
#         elif granularity == "week":
#             # 这里可以拆分成周的范围，例如按周返回
#             return time_range.split("到")
#         elif granularity == "month":
#             # 返回按月拆分的时间范围
#             return time_range.split("到")
#         elif granularity == "year":
#             # 按年拆分
#             return time_range.split("到")
#         else:
#             return time_range.split("到")  # 默认按天处理
#
#
# class VideoGenerationPipeline:
#     def __init__(self):
#         self.llm_service = LLMService()
#
#         # 初始化步骤
#         self.topic_time_range_parser = TopicTimeRangeParser(self.llm_service)
#         self.fetch_data_step = FetchDataStep(self.llm_service)
#
#     def run(self, topic: str, time_range: str):
#         # 第一步：解析 topic 和时间范围
#         parsed_info = self.topic_time_range_parser.parse_topic_and_time_range(topic, time_range)
#         topic = parsed_info.get("topic")
#         granularity = parsed_info.get("granularity")
#
#         # 第二步：按粒度分割时间范围，获取数据
#         fetched_data = self.fetch_data_step.fetch_data_by_granularity(topic, time_range, granularity)
#
#         # 第三步：合并所有数据（如果有多个时间段的数据）
#         all_data = []
#         if fetched_data:
#             all_data.extend(fetched_data)
#
#         # 输出最终结果
#         print(f"合并后的数据: {all_data}")
#
#
# # 测试管道
# video_pipeline = VideoGenerationPipeline()
# video_pipeline.run("北京天气温度", "2026-02-21到2026-02-28")

import logging
import re
from dataclasses import dataclass
from typing import List, Dict, Any, Optional


# 补充 DataPoint 数据类定义（根据业务场景完善字段）
@dataclass
class DataPoint:
    date: str
    value: Any


@dataclass(frozen=True)
class FetchDataInput:
    topic: str
    time_range: str


@dataclass(frozen=True)
class FetchDataOutput:
    data_points: List[DataPoint]
    raw_response: str


from app.services.llm_service import LLMService, _best_effort_parse_json
from openai import OpenAI
import os

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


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


class VideoGenerationPipeline:
    def __init__(self):
        self.llm_service = LLMService()

        # 初始化步骤
        self.fetch_data_step = FetchDataStep(self.llm_service)

    def run(self, topic: str, time_range: str):
        # 构造输入参数
        pipeline_input = FetchDataInput(topic=topic, time_range=time_range)

        # 调用fetch_data_step（符合示例调用方式）
        fetch_result: FetchDataOutput = self.fetch_data_step.run(
            None, pipeline_input  # ctx暂时传None，可根据实际业务调整
        ).output

        # 输出最终结果
        print(f"数据点列表: {fetch_result.data_points}")
        print(f"原始响应文本: {fetch_result.raw_response}")
        return fetch_result


# 测试管道
if __name__ == "__main__":
    video_pipeline = VideoGenerationPipeline()
    video_pipeline.run("北京天气温度", "2026-02-21到2026-02-28")