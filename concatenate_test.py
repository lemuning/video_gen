import os
import logging
from dataclasses import dataclass
from typing import List, Any, Dict, Tuple
import tempfile
import shutil
import cv2
import ffmpeg
from moviepy.editor import (
    VideoFileClip,
    concatenate_videoclips,
    CompositeVideoClip,
    ColorClip
)

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ==================== 分辨率融合配置 ====================
# 策略1：自动适配（以最大分辨率为基准，小视频居中，背景填充黑色）
# 策略2：强制统一为指定分辨率（如下示例：1280x720）
TARGET_RESOLUTION = None  # 设置为 (width, height) 强制统一分辨率，None则自动适配
FILL_COLOR = (0, 0, 0)  # 背景填充色（黑色）
ASPECT_RATIO_MODE = "preserve"  # 缩放模式：preserve(保持比例) / stretch(拉伸)


# 定义基础 Step 类和 RunContext 类（模拟框架依赖）
class Step:
    name: str = ""

    def __init__(self):
        pass

    def _run(self, ctx: Any, step_input: Any) -> Any:
        raise NotImplementedError


class RunContext:
    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        self.events = []

    def artifact_path(self, filename: str) -> str:
        """生成 artifact 文件路径"""
        os.makedirs(self.base_dir, exist_ok=True)
        return os.path.join(self.base_dir, filename)

    def record_event(self, event: Dict[str, Any]) -> None:
        """记录事件"""
        self.events.append(event)


# 原始代码（Step 7）
@dataclass(frozen=True)
class ConcatenateVideoInput:
    segment_paths: List[str]


@dataclass(frozen=True)
class ConcatenateVideoOutput:
    final_video_path: str


class ConcatenateVideoStep(Step):
    name = "concatenate_video"

    def _run(self, ctx: RunContext, step_input: ConcatenateVideoInput) -> ConcatenateVideoOutput:
        final_path = ctx.artifact_path("step7_final_video.mp4")
        concatenate_videos(step_input.segment_paths, final_path)
        ctx.record_event(
            {"type": "video_concatenated", "path": final_path, "segment_count": len(step_input.segment_paths)})
        logger.info("视频拼接完成", extra={"path": final_path})
        return ConcatenateVideoOutput(final_video_path=final_path)


class VideoConcatenationError(Exception):
    """自定义的视频拼接错误"""
    pass


# ==================== 核心分辨率处理函数 ====================
def get_video_resolution(video_path: str) -> Tuple[int, int]:
    """获取视频分辨率（宽, 高）"""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise VideoConcatenationError(f"无法读取视频分辨率: {video_path}")
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return (width, height)


def get_max_resolution(video_paths: List[str]) -> Tuple[int, int]:
    """获取多个视频中的最大分辨率"""
    max_width, max_height = 0, 0
    for path in video_paths:
        w, h = get_video_resolution(path)
        max_width = max(max_width, w)
        max_height = max(max_height, h)
    return (max_width, max_height)


def normalize_video_resolution(clip: VideoFileClip, target_size: Tuple[int, int],
                               fill_color: Tuple[int, int, int] = (0, 0, 0)) -> CompositeVideoClip:
    """
    标准化视频分辨率：将视频缩放到适配目标分辨率，居中显示，背景填充指定颜色
    兼容所有版本的MoviePy
    """
    target_w, target_h = target_size
    clip_w, clip_h = clip.size

    # 计算缩放比例（保持宽高比）
    if ASPECT_RATIO_MODE == "preserve":
        scale = min(target_w / clip_w, target_h / clip_h)
        new_w = int(clip_w * scale)
        new_h = int(clip_h * scale)
    else:
        # 拉伸模式（不推荐，会变形）
        new_w, new_h = target_w, target_h

    # 兼容所有版本的resize调用
    try:
        # 新版MoviePy
        resized_clip = clip.resize(size=(new_w, new_h))
    except TypeError:
        # 旧版MoviePy
        resized_clip = clip.resize((new_w, new_h))

    # 创建背景画布
    background = ColorClip(size=target_size, color=fill_color, duration=clip.duration)

    # 计算居中位置
    x_pos = (target_w - new_w) // 2
    y_pos = (target_h - new_h) // 2

    # 合成视频（背景 + 居中的缩放后视频）
    composite_clip = CompositeVideoClip([background, resized_clip.set_position((x_pos, y_pos))])

    # 保持原视频的帧率和音频
    composite_clip.fps = clip.fps
    composite_clip.audio = clip.audio

    return composite_clip


# 核心视频拼接实现（完全兼容旧版MoviePy）
def concatenate_videos(input_paths: List[str], output_path: str) -> str:
    """
    拼接多个视频文件为单个视频（自动融合不同分辨率）。
    兼容所有版本的MoviePy，无版本特定参数
    """
    logger.info("开始拼接视频（带分辨率融合）", extra={"count": len(input_paths), "output": output_path})

    # 确保输出目录存在
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    clips = []
    normalized_clips = []

    try:
        # 1. 加载所有视频片段（完全兼容旧版MoviePy）
        video_resolutions = []
        for path in input_paths:
            if not os.path.exists(path):
                raise VideoConcatenationError(f"视频文件不存在: {path}")

            # 基础加载方式，兼容所有版本
            clip = VideoFileClip(path, audio=True)
            clips.append(clip)

            # 记录分辨率
            res = get_video_resolution(path)
            video_resolutions.append(res)
            logger.info(f"加载视频片段", extra={
                "path": path,
                "duration": clip.duration,
                "resolution": f"{res[0]}x{res[1]}"
            })

        if not clips:
            raise VideoConcatenationError("没有可拼接的视频片段")

        # 2. 确定目标分辨率
        if TARGET_RESOLUTION:
            target_res = TARGET_RESOLUTION
            logger.info(f"使用指定目标分辨率: {target_res[0]}x{target_res[1]}")
        else:
            target_res = get_max_resolution(input_paths)
            logger.info(f"自动适配最大分辨率: {target_res[0]}x{target_res[1]}")

        # 3. 标准化所有视频片段的分辨率
        for i, clip in enumerate(clips):
            logger.info(f"标准化视频 {i + 1} 分辨率", extra={
                "original": f"{clip.size[0]}x{clip.size[1]}",
                "target": f"{target_res[0]}x{target_res[1]}"
            })
            normalized_clip = normalize_video_resolution(clip, target_res, FILL_COLOR)
            normalized_clips.append(normalized_clip)

        # 4. 拼接标准化后的视频
        final_clip = concatenate_videoclips(normalized_clips, method="compose")

        # 5. 写入拼接后的视频（基础参数，兼容所有版本）
        final_clip.write_videofile(
            output_path,
            codec="libx264",
            audio_codec="aac",
            fps=30,  # 统一帧率
            logger=None,
            verbose=False
        )

        # 验证输出文件
        if not os.path.exists(output_path):
            raise VideoConcatenationError(f"拼接失败：输出文件未生成 {output_path}")

        logger.info("视频拼接完成（分辨率融合）", extra={
            "output": output_path,
            "duration": final_clip.duration,
            "final_resolution": f"{target_res[0]}x{target_res[1]}"
        })
        return output_path

    except Exception as e:
        raise VideoConcatenationError(f"视频拼接失败: {str(e)}") from e

    finally:
        # 释放所有资源
        for clip in clips + normalized_clips:
            try:
                clip.close()
            except Exception as close_e:
                logger.warning("释放视频资源失败", extra={"error": str(close_e)})


# 获取视频文件信息的辅助函数
def get_video_info(video_path: str) -> Dict[str, Any]:
    """获取视频文件的详细信息"""
    if not os.path.exists(video_path):
        return {"error": "文件不存在", "path": video_path}

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return {"error": "无法打开视频文件", "path": video_path}

    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = frame_count / fps if fps > 0 else 0
        file_size = os.path.getsize(video_path) / (1024 * 1024)

        return {
            "path": video_path,
            "resolution": f"{width}x{height}",
            "fps": round(fps, 2),
            "frame_count": frame_count,
            "duration_seconds": round(duration, 2),
            "file_size_mb": round(file_size, 2),
            "error": None
        }
    except Exception as e:
        return {"error": f"获取视频信息失败: {str(e)}", "path": video_path}
    finally:
        cap.release()


# 测试主函数
def test_concatenate_video_step():
    """测试视频拼接步骤（带分辨率融合）"""
    # 1. 准备测试环境
    test_dir = "video_concat_test_3"
    ctx = RunContext(base_dir=test_dir)

    try:
        # 2. 测试视频片段路径
        test_segments = [
            r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step4_i2v_segment_1.mp4",
            r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step6_r2v_segment_2.mp4",
            r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step6_r2v_segment_3.mp4",
            r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step6_r2v_segment_4.mp4",
            r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step6_r2v_segment_5.mp4"
        ]

        # 验证文件存在性
        missing_files = [path for path in test_segments if not os.path.exists(path)]
        if missing_files:
            raise FileNotFoundError(f"以下视频文件不存在: {', '.join(missing_files)}")

        # 3. 打印各分段视频参数
        print("=" * 60)
        print("各视频分段参数:")
        print("=" * 60)
        total_duration = 0
        for i, segment_path in enumerate(test_segments, 1):
            info = get_video_info(segment_path)
            print(f"\n分段 {i}:")
            for key, value in info.items():
                print(f"  {key}: {value}")
            if info.get("error") is None and info.get("duration_seconds"):
                total_duration += info["duration_seconds"]

        # 4. 执行视频拼接步骤
        step = ConcatenateVideoStep()
        step_input = ConcatenateVideoInput(segment_paths=test_segments)
        step_output = step._run(ctx, step_input)

        # 5. 打印最终拼接视频参数
        print("\n" + "=" * 60)
        print("最终拼接视频参数（分辨率融合后）:")
        print("=" * 60)
        final_info = get_video_info(step_output.final_video_path)
        for key, value in final_info.items():
            print(f"  {key}: {value}")

        # 6. 打印拼接结果统计
        print("\n" + "=" * 60)
        print("拼接结果统计:")
        print("=" * 60)
        print(f"拼接的分段数量: {len(test_segments)}")
        print(f"预期总时长: {round(total_duration, 2)} 秒")
        print(f"实际总时长: {final_info.get('duration_seconds', 'N/A')} 秒")
        print(f"最终视频路径: {step_output.final_video_path}")

        return step_output.final_video_path

    finally:
        print(f"\n测试文件保留路径: {test_dir}")


# 运行测试
if __name__ == "__main__":
    # 检查依赖
    try:
        import cv2
        from moviepy.editor import VideoFileClip
    except ImportError as e:
        print("请先安装依赖:")
        print("pip install opencv-python moviepy")
        exit(1)

    # 执行测试
    try:
        final_video_path = test_concatenate_video_step()
        print(f"\n✅ 测试完成！最终视频已生成: {final_video_path}")
    except Exception as e:
        logger.error(f"测试失败: {str(e)}", exc_info=True)
        raise
