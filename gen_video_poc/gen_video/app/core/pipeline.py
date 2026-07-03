import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional, List

from app.core.business_steps import (
    BuildReferenceUrlsInput,
    BuildReferenceUrlsOutput,
    BuildReferenceUrlsStep,
    ConcatenateVideoInput,
    ConcatenateVideoOutput,
    ConcatenateVideoStep,
    FetchDataInput,
    FetchDataOutput,
    TopicTimeRangeParser,
    FetchDataStep,
    GenerateChartInput,
    GenerateChartOutput,
    GenerateChartStep,
    GenerateI2VInput,
    GenerateI2VOutput,
    GenerateI2VStep,
    GenerateR2VInput,
    GenerateR2VOutput,
    GenerateR2VStep,
    GenerateR2VStep2,
    GenerateScenesInput,
    GenerateScenesOutput,
    GenerateScenesStep,
)
from app.core.run_context import RunContext, new_run_id
from app.services.llm_service import LLMService
from app.services.video_service import WanVideoService

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineInput:
    """Pipeline输入参数"""
    topic: str = "月度销售额"
    time_range: str = "2023-01-01到2023-12-31"
    chart_image_path: Optional[str] = None  # 如果提供，跳过Step1和Step2
    avatar_image_path: Optional[str] = None  # 可选：数字人图片


@dataclass(frozen=True)
class PipelineOutput:
    """Pipeline输出结果"""
    run_id: str
    final_video_path: str
    chart_path: Optional[str] = None
    scenes_count: int = 0
    segment_paths: List[str] = None  # 修复类型注解，从list[str]改为List[str]


class VideoGenerationPipeline:
    """
    视频生成Pipeline编排器。
    负责按顺序执行各个Step，并管理它们之间的数据流转。
    """

    def __init__(self):
        self.llm_service = LLMService()
        self.video_service = WanVideoService()

        self.topic_time_range_parser = TopicTimeRangeParser(self.llm_service)
        # 初始化所有Step
        self.fetch_data_step = FetchDataStep(self.llm_service)
        self.generate_chart_step = GenerateChartStep()
        self.generate_scenes_step = GenerateScenesStep(self.llm_service)
        self.generate_i2v_step = GenerateI2VStep(self.video_service)
        self.build_reference_urls_step = BuildReferenceUrlsStep()
        self.generate_r2v_step = GenerateR2VStep(self.video_service)
        self.generate_r2v_step2 = GenerateR2VStep2(self.video_service)
        self.concatenate_video_step = ConcatenateVideoStep()

    def run(self, ctx: RunContext, pipeline_input: PipelineInput) -> PipelineOutput:
        """
        执行完整的视频生成流程。
        """
        logger.info("Pipeline开始执行", extra={"run_id": ctx.run_id, "topic": pipeline_input.topic})

        ctx.record_event({
            "type": "pipeline_start",
            "topic": pipeline_input.topic,
            "time_range": pipeline_input.time_range,
            "has_chart_image": pipeline_input.chart_image_path is not None,
            "has_avatar_image": pipeline_input.avatar_image_path is not None,
        })

        # =============================
        # Step 1: 拉取数据（如果未提供图表）
        # =============================
        if pipeline_input.chart_image_path:
            logger.info("跳过数据拉取和图表生成，使用提供的图表", extra={"path": pipeline_input.chart_image_path})
            # 将外部图表复制到artifacts目录
            chart_path = ctx.copy_in(pipeline_input.chart_image_path, "step2_chart.png")
            ctx.record_event({"type": "chart_provided", "source": pipeline_input.chart_image_path, "saved_to": chart_path})

            step_input = GenerateScenesInput(
                chart_image_path=chart_path,
                topic=pipeline_input.topic,  # 输入的主题
                range=pipeline_input.time_range,  # 解析出的时间粒度
                # data_points=fetch_result.data_points,
            )
        else:
            # 修复：创建新的变量名，不要覆盖原来的pipeline_input
            fetch_data_input = FetchDataInput(
                topic=pipeline_input.topic,
                time_range=pipeline_input.time_range
            )

            # 调用fetch_data_step
            fetch_result: FetchDataOutput = self.fetch_data_step.run(
                ctx,  # 修复：传入正确的ctx，而不是None
                fetch_data_input
            ).output

            # 日志输出（修复格式化问题）
            logger.info("数据拉取完成", extra={
                "data_points_count": len(fetch_result.data_points),
                "raw_response_length": len(fetch_result.raw_response)
            })
            print(f"数据点列表: {fetch_result.data_points}")
            print(f"原始响应文本: {fetch_result.raw_response[:200]}...")  # 截断避免输出过长

            # =============================
            # Step 2: 生成图表
            # =============================
            chart_result: GenerateChartOutput = self.generate_chart_step.run(
                ctx, GenerateChartInput(data_points=fetch_result.data_points)
            ).output
            chart_path = chart_result.chart_path
            logger.info("图表生成完成", extra={"chart_path": chart_path})

            step_input = GenerateScenesInput(
                chart_image_path=chart_path,
                topic=pipeline_input.topic,  # 输入的主题
                range=pipeline_input.time_range,  # 解析出的时间粒度
                data_points=fetch_result.data_points
            )

        # =============================
        # Step 3: VL分镜
        # =============================
        # step_input = GenerateScenesInput(
        #     chart_image_path=chart_path,
        #     topic=pipeline_input.topic,  # 输入的主题
        #     range=pipeline_input.time_range,  # 解析出的时间粒度
        #     data_points=fetch_result.data_points,
        # )
        scenes_result: GenerateScenesOutput = self.generate_scenes_step.run(
            # ctx, GenerateScenesInput(chart_image_path=chart_path)
            ctx, step_input
        ).output
        scenes = scenes_result.scenes

        if not scenes:
            raise ValueError("未生成任何分镜")

        logger.info("分镜生成完成", extra={"count": len(scenes)})
        print(f"生成{len(scenes)}个分镜: {scenes}")

        # =============================
        # Step 4: I2V生成基准视频（第一个分镜）
        # =============================
        # first_scene = scenes[0]
        # i2v_result: GenerateI2VOutput = self.generate_i2v_step.run(
        #     ctx, GenerateI2VInput(scene=first_scene, chart_image_path=chart_path)
        # ).output
        #
        # segment_paths = [i2v_result.local_video_path]
        # logger.info("基准视频生成完成", extra={
        #     "scene": first_scene.scene,
        #     "video_url": i2v_result.video_url,
        #     "local_path": i2v_result.local_video_path
        # })
        # =============================
        # Step 4: R2V生成基准视频（第一个分镜）
        # =============================
        first_scene = scenes[0]
        ref_result1: BuildReferenceUrlsOutput = self.build_reference_urls_step.run(
            ctx,
            BuildReferenceUrlsInput(
                # first_video_url=i2v_result.video_url,
                # first_video_url="",
                # chart_image_path=chart_path,
                avatar_image_path=pipeline_input.avatar_image_path or r"D:\download\1.webp",  # 现在可以正确访问了
                first_video_url="",
                chart_image_path=""
            ),
        ).output
        r2v_input1 = GenerateR2VInput(
            scenes = [first_scene],
            reference_urls = ref_result1.reference_urls,
        )
        r2v_step_result1 = self.generate_r2v_step.run(ctx, r2v_input1)
        r2v_result1: GenerateR2VOutput = r2v_step_result1.output
        segment_paths = [r2v_result1.segment_paths[0]]
        logger.info("基准视频生成完成", extra={
            "scene": first_scene.scene,
            "video_url": r2v_result1.segment_paths[0],
            "local_path": r2v_result1.segment_paths[0]
        })

        # =============================
        # Step 5: 构建reference_urls
        # =============================
        ref_input2 = BuildReferenceUrlsInput(
            # first_video_url=i2v_result.video_url,
            first_video_url=r2v_result1.segment_urls[0],
            chart_image_path="",
            avatar_image_path=""
            # chart_image_path=chart_path,
            # avatar_image_path=pipeline_input.avatar_image_path,  # 现在可以正确访问了
        )
        ref_result2: BuildReferenceUrlsOutput = self.build_reference_urls_step.run(
            ctx,
            # ref_input1.first_video_url
            BuildReferenceUrlsInput(
                # first_video_url=i2v_result.video_url,
                first_video_url=r2v_result1.segment_urls[0],
                chart_image_path="",
                avatar_image_path=""
                # chart_image_path=chart_path,
                # avatar_image_path=pipeline_input.avatar_image_path,  # 现在可以正确访问了
            )
        ).output
        logger.info("参考URL构建完成", extra={"count": len(ref_result2.reference_urls)})

        # =============================
        # Step 6: R2V批量生成（剩余分镜）
        # =============================
        if len(scenes) > 1:
            # 修复：应该从第二个分镜开始，而不是第四个（scenes[1:] 而不是 scenes[3:]）
            r2v_input2 = GenerateR2VInput(
                scenes=scenes[1:],  # 从第二个分镜开始
                reference_urls=ref_result2.reference_urls
            )
            # 修复：先获取StepResult，再取output属性
            r2v_step_result = self.generate_r2v_step2.run(ctx, r2v_input2)
            r2v_result2: GenerateR2VOutput = r2v_step_result.output

            segment_paths.extend(r2v_result2.segment_paths)
            logger.info("R2V批量生成完成", extra={"count": len(r2v_result2.segment_paths)})
        else:
            logger.info("只有一个分镜，跳过R2V生成")

        # =============================
        # Step 7: 拼接视频
        # =============================
        concat_step_result = self.concatenate_video_step.run(
            ctx, ConcatenateVideoInput(
                segment_paths=segment_paths,
                chart_image_path=chart_path,
                concat_type="slide")
        )
        concat_result: ConcatenateVideoOutput = concat_step_result.output

        ctx.record_event({
            "type": "pipeline_complete",
            "final_video": concat_result.final_video_path,
            "total_segments": len(segment_paths),
            "scenes_count": len(scenes)
        })

        logger.info("Pipeline执行完成", extra={"final_video": concat_result.final_video_path})

        return PipelineOutput(
            run_id=ctx.run_id,
            final_video_path=concat_result.final_video_path,
            chart_path=chart_path,
            scenes_count=len(scenes),
            segment_paths=segment_paths,
        )

