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
from app.utils.video_util import concatenate_videos_with_smooth_transition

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
            # 使用修复后的LLMService调用
            result = self.llm_service.chat_json(prompt=prompt)
            logger.info(f"解析请求输入: {prompt}")
            logger.info(f"LLM解析结果: {result.raw_text}")
            parsed_json = result.parsed_json
            if parsed_json and isinstance(parsed_json, dict):
                logger.info(f"成功解析出主题和粒度: {parsed_json}")
                return parsed_json
            else:
                logger.error(f"无法解析数据，返回内容：{result.raw_text[:200]}")
                return {"topic": topic, "granularity": "day"}

            # 调用LLM进行解析
            # client = OpenAI(api_key="sk-f052e58d676a4b81a23aaee8ea4a3c27",
            #                 base_url="https://dashscope.aliyuncs.com/api/v2/apps/protocols/compatible-mode/v1")
            # response = client.responses.create(
            #     model="qwen3.5-flash",  # 使用适合的模型
            #     input=prompt,
            #     extra_body={"enable_search": True, "enable_thinking": True}
            # )
            #
            # logger.info(f"解析请求输入: {prompt}")
            # logger.info(f"LLM解析结果: {response.output_text}")

            # 尝试解析返回的JSON数据
            # parsed_json = _best_effort_parse_json(response.output_text)
            #
            # if parsed_json and isinstance(parsed_json, dict):
            #     logger.info(f"成功解析出主题和粒度: {parsed_json}")
            #     return parsed_json
            # else:
            #     logger.error(f"无法解析数据，返回内容：{response.output_text[:200]}")
            #     return {"topic": topic, "granularity": "day"}  # 默认按天粒度返回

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

        # 保存最终数据
        ctx.save_json("step1_fetch_data.json", [{"date": dp.date, "value": dp.value} for dp in data_points])
        logger.info("数据拉取完成", extra={"count": len(data_points), "granularity": granularity})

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
        # # 分割时间范围
        # start_date, end_date = self.split_time_range(time_range, granularity)
        #
        # 请求的 prompt 模板
        prompt = f"""
        任务：通过联网搜索获取{topic}在{time_range}内的精准数据，并返回每个时间单位的数据（按{granularity}粒度）。请返回完整的时间序列。
        1. 数据格式：JSON数组，每个元素包含 "date" 和 "value" 字段。
        2. 若某一时间单位没有数据，返回前一天的数据。
        3. 若无数据，返回空数组[]。
        """
        # raw_response = ""
        # data_points = []
        #
        # try:
        #     # 使用修复后的LLMService调用
        #     extra_body = {
        #         "tools": [{"type": "web_search"}, {"type": "web_extractor"}]
        #     }
        #     result = self.llm_service.chat_json(
        #         prompt=prompt,
        #         # extra_body=extra_body,
        #         # max_tokens=3000
        #     )
        #
        #     raw_response = result.raw_text
        #     logger.info(f"请求的输入: {prompt}")
        #     logger.info(f"模型响应原始文本: {raw_response}")
        #
        #     parsed_json = result.parsed_json
        #     if parsed_json and isinstance(parsed_json, list):
        #         logger.info(f"成功获取到数据: {parsed_json}")
        #         # 将原始字典列表转换为DataPoint对象列表
        #         data_points = [DataPoint(date=item.get("date", ""), value=item.get("value", 0)) for item in parsed_json]
        #     else:
        #         logger.error(f"无法解析数据，返回内容：{raw_response[:200]}")
        #
        # except Exception as e:
        #     logger.error(f"获取数据失败: {str(e)}")
        #     raw_response = str(e)
        #
        # return data_points, raw_response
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
    topic: str          # 添加主题
    range: str    # 添加时间粒度
    data_points: List[DataPoint]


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

        # 修改prompt，传入 data_points 列表
        data_points_text = step_input.data_points

        # 修改prompt，添加topic和granularity
        prompt = f"""
        你是一名专业的数据分析视频脚本编导。

        主题：{step_input.topic}
        时间范围：{step_input.range}
        
        以下是数据点列表：
        {data_points_text}

        请根据图表生成数据解读视频分镜。

        要求：

        1 每段口播 40-55 字
        2 每段必须是完整一句话
        3 语言自然，适合数字人口播
        4 每段描述不同的数据变化
        5 不要重复
        6 不允许超过60字

        输出格式必须是 JSON 数组：

        [
          {{
            "scene": 1,
            "text": "口播文本"
          }}
        ]

        只输出 JSON，不要解释。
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
    first_video_url: Optional[str]
    chart_image_path: Optional[str]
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
        ctx.save_json(f"step4_r2v_payload_{index}.json", payload)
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

class GenerateR2VStep2(Step[GenerateR2VInput, GenerateR2VOutput]):
    name = "generate_r2v"

    def __init__(self, video_service: WanVideoService):
        self.video_service = video_service

    async def _generate_one(
        self, ctx: RunContext, session: aiohttp.ClientSession, scene: Scene, reference_urls: List[str], index: int
    ) -> tuple[str, str]:
        payload = self.video_service.build_r2v_payload2(text=scene.text, reference_urls=reference_urls)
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
    chart_image_path: str
    concat_type: str
    # output_path: str
    # transition_duration: float




@dataclass(frozen=True)
class ConcatenateVideoOutput:
    final_video_path: str


class ConcatenateVideoStep(Step[ConcatenateVideoInput, ConcatenateVideoOutput]):
    name = "concatenate_video"

    def _run(self, ctx: RunContext, step_input: ConcatenateVideoInput) -> ConcatenateVideoOutput:
        final_path = ctx.artifact_path("step7_final_video.mp4")
        concatenate_videos_with_smooth_transition(
            step_input.segment_paths,
            step_input.chart_image_path,
            step_input.concat_type,
            0.5,
            final_path
        )

        ctx.record_event({"type": "video_concatenated", "path": final_path, "segment_count": len(step_input.segment_paths)})
        logger.info("视频拼接完成", extra={"path": final_path})
        return ConcatenateVideoOutput(final_video_path=final_path)
