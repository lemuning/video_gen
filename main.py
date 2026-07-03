"""
视频生成主入口。
负责参数解析、RunContext创建、日志配置和Pipeline启动。
"""
import argparse
import logging
import os
import sys
from pathlib import Path

from app.config import settings
from app.config.logging import configure_logging
from app.core.pipeline import PipelineInput, VideoGenerationPipeline
from app.core.run_context import RunContext, new_run_id

logger = logging.getLogger(__name__)


def create_run_context(output_dir: str = None) -> RunContext:
    """
    创建新的运行上下文，包含run_id、目录结构和manifest。
    """
    output_dir = output_dir or settings.OUTPUT_DIR
    run_id = new_run_id()
    run_dir = os.path.join(output_dir, run_id)
    artifacts_dir = os.path.join(run_dir, "artifacts")
    manifest_path = os.path.join(run_dir, "manifest.jsonl")

    ctx = RunContext(
        run_id=run_id,
        run_dir=run_dir,
        artifacts_dir=artifacts_dir,
        manifest_path=manifest_path,
    )
    ctx.ensure_dirs()

    # 配置日志（按run归档）
    log_file = configure_logging(
        run_dir=run_dir,
        level=settings.LOG_LEVEL,
        console=True,
    )

    logger.info("RunContext已创建", extra={"run_id": run_id, "run_dir": run_dir, "log_file": log_file})
    return ctx


def main():
    """
    主函数：解析参数、创建上下文、执行Pipeline。
    """
    parser = argparse.ArgumentParser(description="视频生成Pipeline")
    parser.add_argument(
        "--topic",
        type=str,
        default="月度销售额",
        help="数据主题（用于LLM拉取数据）",
    )
    parser.add_argument(
        "--time-range",
        type=str,
        default="2023-01-01到2023-12-31",
        help="时间范围（用于LLM拉取数据）",
    )
    parser.add_argument(
        "--chart-image",
        type=str,
        default=None,
        help="图表图片路径（如果提供，将跳过数据拉取和图表生成步骤）",
    )
    parser.add_argument(
        "--avatar-image",
        type=str,
        default=None,
        help="数字人图片路径（可选，用于R2V参考）",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=None,
        help=f"输出目录（默认: {settings.OUTPUT_DIR}）",
    )

    args = parser.parse_args()

    # 验证输入文件
    if args.chart_image and not os.path.exists(args.chart_image):
        print(f"错误: 图表图片不存在: {args.chart_image}", file=sys.stderr)
        sys.exit(1)

    if args.avatar_image and not os.path.exists(args.avatar_image):
        print(f"错误: 数字人图片不存在: {args.avatar_image}", file=sys.stderr)
        sys.exit(1)

    # 创建运行上下文
    ctx = create_run_context(output_dir=args.output_dir)

    try:
        # 构建Pipeline输入
        pipeline_input = PipelineInput(
            topic=args.topic,
            time_range=args.time_range,
            chart_image_path=args.chart_image,
            avatar_image_path=args.avatar_image,
        )

        # 执行Pipeline
        pipeline = VideoGenerationPipeline()
        result = pipeline.run(ctx, pipeline_input)

        # 输出结果
        print("\n" + "=" * 60)
        print("✅ 视频生成完成！")
        print("=" * 60)
        print(f"运行ID: {result.run_id}")
        print(f"最终视频: {result.final_video_path}")
        print(f"分镜数量: {result.scenes_count}")
        print(f"运行目录: {ctx.run_dir}")
        print(f"日志文件: {os.path.join(ctx.run_dir, 'logs', 'app.log')}")
        print(f"Manifest: {ctx.manifest_path}")
        print("=" * 60 + "\n")

        logger.info("主流程完成", extra={"run_id": result.run_id, "final_video": result.final_video_path})

    except KeyboardInterrupt:
        logger.warning("用户中断")
        print("\n⚠️  用户中断", file=sys.stderr)
        sys.exit(130)
    except Exception as e:
        logger.exception("Pipeline执行失败", exc_info=e)
        print(f"\n❌ 错误: {e}", file=sys.stderr)
        print(f"详细日志请查看: {os.path.join(ctx.run_dir, 'logs', 'app.log')}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    # 兼容旧代码的直接调用方式（如果提供了图表路径）
    import sys

    if len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
        # 旧方式：python main.py <chart_image_path> [avatar_image_path]
        chart_path = sys.argv[1]
        avatar_path = sys.argv[2] if len(sys.argv) > 2 else None

        ctx = create_run_context()
        try:
            pipeline_input = PipelineInput(
                chart_image_path=chart_path,
                avatar_image_path=avatar_path,
            )
            pipeline = VideoGenerationPipeline()
            result = pipeline.run(ctx, pipeline_input)
            print(f"\n✅ 完成: {result.final_video_path}\n")
        except Exception as e:
            logger.exception("执行失败", exc_info=e)
            print(f"\n❌ 错误: {e}\n", file=sys.stderr)
            sys.exit(1)
    else:
        # 新方式：使用argparse
        main()
