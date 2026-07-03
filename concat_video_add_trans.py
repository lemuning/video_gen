# import os
# import tempfile
# import logging
# from dataclasses import dataclass
# from typing import List, Any, Dict, Tuple
# import cv2
# from moviepy.editor import (
#     VideoFileClip,
#     concatenate_videoclips
# )
#
# # 配置日志
# logging.basicConfig(level=logging.INFO)
# logger = logging.getLogger(__name__)
#
# # ==================== 核心配置 ====================
# # 分辨率配置
# TARGET_RESOLUTION = None  # None=自动适配最大分辨率，或指定 (width, height)
# FILL_COLOR = (0, 0, 0)  # 背景填充色（RGB）
#
# # 转场配置
# TRANSITION_DURATION = 0.5  # 转场时长（秒）
# TRANSITION_TYPE = "wipe"  # crossfade / slide / wipe
# # crossfade 淡入淡出（前一段淡出，后一段淡入）-最稳定/slide 滑动（后一段从右侧滑入覆盖前一段）/wipe 擦除（从左到右擦除显示后一段）
#
# # 临时文件配置
# TEMP_DIR = "temp_normalized_videos"
#
#
# # 定义基础类
# class Step:
#     name = ""
#
#     def __init__(self): pass
#
#     def _run(self, ctx: Any, step_input: Any) -> Any: raise NotImplementedError
#
#
# class RunContext:
#     def __init__(self, base_dir: str):
#         self.base_dir = base_dir
#         self.events = []
#
#     def artifact_path(self, filename: str) -> str:
#         os.makedirs(self.base_dir, exist_ok=True)
#         return os.path.join(self.base_dir, filename)
#
#     def record_event(self, event: Dict[str, Any]) -> None:
#         self.events.append(event)
#
#
# # 数据类
# @dataclass(frozen=True)
# class ConcatenateVideoInput:
#     segment_paths: List[str]
#
#
# @dataclass(frozen=True)
# class ConcatenateVideoOutput:
#     final_video_path: str
#
#
# class ConcatenateVideoStep(Step):
#     name = "concatenate_video"
#
#     def _run(self, ctx: RunContext, step_input: ConcatenateVideoInput) -> ConcatenateVideoOutput:
#         final_path = ctx.artifact_path("step7_final_video.mp4")
#         # 创建临时目录
#         os.makedirs(TEMP_DIR, exist_ok=True)
#         try:
#             concatenate_videos_with_smooth_transition(step_input.segment_paths, final_path)
#         finally:
#             # 清理临时文件（可选，调试时可注释）
#             # import shutil
#             # shutil.rmtree(TEMP_DIR, ignore_errors=True)
#             pass
#         ctx.record_event(
#             {"type": "video_concatenated", "path": final_path, "segment_count": len(step_input.segment_paths)})
#         logger.info("视频拼接完成（带平滑过渡）", extra={"path": final_path})
#         return ConcatenateVideoOutput(final_video_path=final_path)
#
#
# class VideoConcatenationError(Exception):
#     """自定义视频拼接错误"""
#     pass
#
#
# # ==================== 工具函数 ====================
# def get_video_resolution(video_path: str) -> Tuple[int, int]:
#     """获取视频分辨率"""
#     cap = cv2.VideoCapture(video_path)
#     if not cap.isOpened():
#         raise VideoConcatenationError(f"无法读取视频分辨率: {video_path}")
#     width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
#     height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
#     cap.release()
#     return (width, height)
#
#
# def get_max_resolution(video_paths: List[str]) -> Tuple[int, int]:
#     """获取最大分辨率"""
#     max_w, max_h = 0, 0
#     for path in video_paths:
#         w, h = get_video_resolution(path)
#         max_w, max_h = max(max_w, w), max(max_h, h)
#     return (max_w, max_h)
#
#
# def normalize_video_to_file(input_path: str, output_path: str, target_size: Tuple[int, int]):
#     """
#     将视频标准化到指定分辨率并导出为文件（解决CompositeClip的资源问题）
#     """
#     clip = VideoFileClip(input_path, audio=True)
#     clip_w, clip_h = clip.size
#     target_w, target_h = target_size
#
#     # 计算缩放比例（保持宽高比）
#     scale = min(target_w / clip_w, target_h / clip_h)
#     new_w, new_h = int(clip_w * scale), int(clip_h * scale)
#
#     # 缩放视频（兼容新旧版本）
#     try:
#         resized_clip = clip.resize(size=(new_w, new_h))
#     except TypeError:
#         resized_clip = clip.resize((new_w, new_h))
#
#     # 计算居中位置
#     x = (target_w - new_w) // 2
#     y = (target_h - new_h) // 2
#
#     # 直接使用ffmpeg命令实现居中填充（比CompositeClip更稳定）
#     ffmpeg_cmd = [
#         'ffmpeg', '-y',
#         '-i', input_path,
#         '-vf', f"scale={new_w}:{new_h},pad={target_w}:{target_h}:{x}:{y}:black",
#         '-c:a', 'copy',
#         '-c:v', 'libx264',
#         '-preset', 'fast',
#         output_path
#     ]
#
#     import subprocess
#     result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
#     if result.returncode != 0:
#         raise VideoConcatenationError(f"视频标准化失败: {result.stderr}")
#
#     clip.close()
#     resized_clip.close()
#
#
# def add_smooth_crossfade(clip1: VideoFileClip, clip2: VideoFileClip, transition_duration: float):
#     """
#     稳定的淡入淡出转场实现
#     """
#     # 确保clip1有足够的时长
#     if clip1.duration <= transition_duration:
#         transition_duration = clip1.duration * 0.5
#         logger.warning(f"转场时长超过视频长度，自动调整为: {transition_duration}秒")
#
#     # 剪辑并添加淡入淡出
#     clip1_end = clip1.subclip(0, clip1.duration - transition_duration).crossfadeout(transition_duration)
#     clip2_start = clip2.crossfadein(transition_duration)
#
#     return clip1_end, clip2_start
#
#
# # ==================== 主拼接函数 ====================
# def concatenate_videos_with_smooth_transition(input_paths: List[str], output_path: str):
#     """
#     稳定的视频拼接+平滑过渡实现
#     步骤：1. 标准化所有视频到临时文件 2. 加载标准化视频 3. 添加转场 4. 拼接
#     """
#     if len(input_paths) < 2:
#         raise VideoConcatenationError("至少需要2个视频片段")
#
#     # 1. 验证输入文件
#     for path in input_paths:
#         if not os.path.exists(path):
#             raise VideoConcatenationError(f"文件不存在: {path}")
#
#     # 2. 确定目标分辨率
#     target_res = TARGET_RESOLUTION or get_max_resolution(input_paths)
#     logger.info(f"目标分辨率: {target_res[0]}x{target_res[1]}")
#
#     # 3. 标准化所有视频到临时文件
#     normalized_paths = []
#     for i, path in enumerate(input_paths):
#         temp_path = os.path.join(TEMP_DIR, f"normalized_{i}.mp4")
#         logger.info(f"标准化视频 {i + 1}: {path} -> {temp_path}")
#         normalize_video_to_file(path, temp_path, target_res)
#         normalized_paths.append(temp_path)
#
#     # 4. 加载标准化后的视频
#     clips = []
#     for path in normalized_paths:
#         clip = VideoFileClip(path, audio=True)
#         clips.append(clip)
#
#     # 5. 准备带转场的片段列表
#     final_clips = []
#
#     # 添加第一个视频的大部分内容（除最后transition_duration秒）
#     first_clip, _ = add_smooth_crossfade(clips[0], clips[1], TRANSITION_DURATION)
#     final_clips.append(first_clip)
#
#     # 处理中间视频
#     for i in range(1, len(clips) - 1):
#         _, current_clip = add_smooth_crossfade(clips[i - 1], clips[i], TRANSITION_DURATION)
#         final_clips.append(current_clip)
#
#     # 处理最后一个视频
#     _, last_clip = add_smooth_crossfade(clips[-2], clips[-1], TRANSITION_DURATION)
#     final_clips.append(last_clip)
#
#     # 6. 拼接所有片段
#     logger.info("开始拼接视频（带平滑过渡）")
#     final_clip = concatenate_videoclips(final_clips, method="chain")
#
#     # 7. 导出最终视频
#     final_clip.write_videofile(
#         output_path,
#         codec="libx264",
#         audio_codec="aac",
#         fps=30,
#         preset="medium",
#         logger=None,
#         verbose=False
#     )
#
#     # 8. 释放所有资源
#     final_clip.close()
#     for clip in clips:
#         clip.close()
#
#     logger.info(f"视频拼接完成: {output_path}")
#
#
# # ==================== 辅助函数 ====================
# def get_video_info(video_path: str) -> Dict[str, Any]:
#     """获取视频信息"""
#     if not os.path.exists(video_path):
#         return {"error": "文件不存在", "path": video_path}
#
#     cap = cv2.VideoCapture(video_path)
#     if not cap.isOpened():
#         return {"error": "无法打开视频", "path": video_path}
#
#     try:
#         fps = cap.get(cv2.CAP_PROP_FPS)
#         w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
#         frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
#         duration = frame_count / fps if fps > 0 else 0
#         size_mb = os.path.getsize(video_path) / (1024 * 1024)
#
#         return {
#             "path": video_path,
#             "resolution": f"{w}x{h}",
#             "fps": round(fps, 2),
#             "duration_seconds": round(duration, 2),
#             "file_size_mb": round(size_mb, 2),
#             "error": None
#         }
#     finally:
#         cap.release()
#
#
# # ==================== 测试函数 ====================
# def test_concatenate_video_step():
#     """测试函数"""
#     test_dir = "video_concat_add_trans_test_2wipe"
#     ctx = RunContext(base_dir=test_dir)
#
#     # 测试视频路径
#     test_segments = [
#         r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step4_i2v_segment_1.mp4",
#         r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step6_r2v_segment_2.mp4",
#     ]
#
#     # 打印分段信息
#     print("=" * 60)
#     print("各视频分段参数:")
#     print("=" * 60)
#     total_duration = 0
#     for i, path in enumerate(test_segments, 1):
#         info = get_video_info(path)
#         print(f"\n分段 {i}:")
#         for k, v in info.items():
#             print(f"  {k}: {v}")
#         if info["error"] is None:
#             total_duration += info["duration_seconds"]
#
#     # 执行拼接
#     step = ConcatenateVideoStep()
#     step_input = ConcatenateVideoInput(segment_paths=test_segments)
#     step_output = step._run(ctx, step_input)
#
#     # 打印结果
#     print("\n" + "=" * 60)
#     print("最终视频参数（带平滑过渡）:")
#     print("=" * 60)
#     final_info = get_video_info(step_output.final_video_path)
#     for k, v in final_info.items():
#         print(f"  {k}: {v}")
#
#     print("\n" + "=" * 60)
#     print("拼接统计:")
#     print("=" * 60)
#     print(f"分段数量: {len(test_segments)}")
#     print(f"预期总时长: {round(total_duration, 2)} 秒")
#     print(f"实际总时长: {final_info['duration_seconds']} 秒")
#     print(f"转场时长: {TRANSITION_DURATION}秒 (淡入淡出)")
#     print(f"输出路径: {step_output.final_video_path}")
#
#     return step_output.final_video_path
#
#
# # 运行测试
# if __name__ == "__main__":
#     # 检查依赖
#     # try:
#     #     import cv2
#     #     import subprocess
#     #
#     #     # 检查ffmpeg是否可用
#     #     subprocess.run(['ffmpeg', '-version'], capture_output=True, check=True)
#     # except ImportError:
#     #     print("请安装依赖: pip install opencv-python")
#     #     exit(1)
#     # except subprocess.CalledProcessError:
#     #     print("错误：未找到ffmpeg，请先安装ffmpeg并添加到系统PATH")
#     #     print("下载地址：https://ffmpeg.org/download.html")
#     #     exit(1)
#
#     try:
#         final_path = test_concatenate_video_step()
#         print(f"\n✅ 测试完成！视频路径: {final_path}")
#     except Exception as e:
#         logger.error(f"测试失败: {str(e)}", exc_info=True)
#         raise

import os
import tempfile
import logging
from dataclasses import dataclass
from typing import List, Any, Dict, Tuple
import cv2
import numpy as np
from moviepy.editor import (
    VideoFileClip,
    concatenate_videoclips,
    CompositeVideoClip,
    VideoClip,
    vfx
)

# 配置日志
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ==================== 核心配置 ====================
# 分辨率配置
TARGET_RESOLUTION = None  # None=自动适配最大分辨率，或指定 (width, height)
FILL_COLOR = (0, 0, 0)  # 背景填充色（RGB）

# 转场配置
TRANSITION_DURATION = 0.5  # 转场时长（秒）
TRANSITION_TYPE = "crossfade"  # 可选：crossfade(淡入淡出) / slide(滑动) / wipe(擦除)
# crossfade 淡入淡出（最稳定）/ slide 滑动（后一段从右侧滑入）/ wipe 擦除（从左到右擦除）

# 临时文件配置
TEMP_DIR = "temp_normalized_videos"


# 定义基础类
class Step:
    name = ""

    def __init__(self): pass

    def _run(self, ctx: Any, step_input: Any) -> Any: raise NotImplementedError


class RunContext:
    def __init__(self, base_dir: str):
        self.base_dir = base_dir
        self.events = []

    def artifact_path(self, filename: str) -> str:
        os.makedirs(self.base_dir, exist_ok=True)
        return os.path.join(self.base_dir, filename)

    def record_event(self, event: Dict[str, Any]) -> None:
        self.events.append(event)


# 数据类 - 新增转场类型参数
@dataclass(frozen=True)
class ConcatenateVideoInput:
    segment_paths: List[str]
    transition_type: str = TRANSITION_TYPE  # 支持输入时指定转场类型
    transition_duration: float = TRANSITION_DURATION  # 支持输入时指定转场时长


@dataclass(frozen=True)
class ConcatenateVideoOutput:
    final_video_path: str


class ConcatenateVideoStep(Step):
    name = "concatenate_video"

    def _run(self, ctx: RunContext, step_input: ConcatenateVideoInput) -> ConcatenateVideoOutput:
        final_path = ctx.artifact_path("step7_final_video.mp4")
        # 创建临时目录
        os.makedirs(TEMP_DIR, exist_ok=True)
        try:
            # 传递转场参数到拼接函数
            concatenate_videos_with_smooth_transition(
                input_paths=step_input.segment_paths,
                output_path=final_path,
                transition_type=step_input.transition_type,
                transition_duration=step_input.transition_duration
            )
        finally:
            # 清理临时文件（可选，调试时可注释）
            # import shutil
            # shutil.rmtree(TEMP_DIR, ignore_errors=True)
            pass
        ctx.record_event(
            {"type": "video_concatenated", "path": final_path,
             "segment_count": len(step_input.segment_paths),
             "transition_type": step_input.transition_type,
             "transition_duration": step_input.transition_duration})
        logger.info(f"视频拼接完成（{step_input.transition_type}转场）", extra={"path": final_path})
        return ConcatenateVideoOutput(final_video_path=final_path)


class VideoConcatenationError(Exception):
    """自定义视频拼接错误"""
    pass


# ==================== 工具函数 ====================
def get_video_resolution(video_path: str) -> Tuple[int, int]:
    """获取视频分辨率"""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise VideoConcatenationError(f"无法读取视频分辨率: {video_path}")
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return (width, height)


def get_max_resolution(video_paths: List[str]) -> Tuple[int, int]:
    """获取最大分辨率"""
    max_w, max_h = 0, 0
    for path in video_paths:
        w, h = get_video_resolution(path)
        max_w, max_h = max(max_w, w), max(max_h, h)
    return (max_w, max_h)


def normalize_video_to_file(input_path: str, output_path: str, target_size: Tuple[int, int]):
    """
    将视频标准化到指定分辨率并导出为文件（解决CompositeClip的资源问题）
    """
    clip = VideoFileClip(input_path, audio=True)
    clip_w, clip_h = clip.size
    target_w, target_h = target_size

    # 计算缩放比例（保持宽高比）
    scale = min(target_w / clip_w, target_h / clip_h)
    new_w, new_h = int(clip_w * scale), int(clip_h * scale)

    # 缩放视频（兼容新旧版本）
    try:
        resized_clip = clip.resize(size=(new_w, new_h))
    except TypeError:
        resized_clip = clip.resize((new_w, new_h))

    # 计算居中位置
    x = (target_w - new_w) // 2
    y = (target_h - new_h) // 2

    # 直接使用ffmpeg命令实现居中填充（比CompositeClip更稳定）
    ffmpeg_cmd = [
        'ffmpeg', '-y',
        '-i', input_path,
        '-vf', f"scale={new_w}:{new_h},pad={target_w}:{target_h}:{x}:{y}:black",
        '-c:a', 'copy',
        '-c:v', 'libx264',
        '-preset', 'fast',
        output_path
    ]

    import subprocess
    result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise VideoConcatenationError(f"视频标准化失败: {result.stderr}")

    clip.close()
    resized_clip.close()


# ==================== 转场效果实现（兼容所有MoviePy版本） ====================
def add_crossfade_transition(clip1: VideoFileClip, clip2: VideoFileClip, duration: float):
    """
    淡入淡出转场（最稳定）
    """
    # 确保clip1有足够的时长
    if clip1.duration <= duration:
        duration = clip1.duration * 0.5
        logger.warning(f"转场时长超过视频长度，自动调整为: {duration}秒")

    # 剪辑并添加淡入淡出
    clip1_end = clip1.subclip(0, clip1.duration - duration).crossfadeout(duration)
    clip2_start = clip2.crossfadein(duration)

    return clip1_end, clip2_start


def add_slide_transition(clip1: VideoFileClip, clip2: VideoFileClip, duration: float):
    """
    滑动转场（后一段从右侧滑入覆盖前一段）- 兼容所有MoviePy版本
    """
    # 确保clip1有足够的时长
    if clip1.duration <= duration:
        duration = clip1.duration * 0.5
        logger.warning(f"转场时长超过视频长度，自动调整为: {duration}秒")

    # 前一段保留到转场前
    clip1_end = clip1.subclip(0, clip1.duration - duration)

    # 获取视频尺寸
    w, h = clip1.size

    # 创建滑动效果的转场片段（兼容旧版本）
    clip2_slide = clip2.subclip(0, duration)

    # 定义位置函数：从右侧滑入
    def slide_position(t):
        # t从0到duration，位置从w到0
        x_pos = w - (w / duration) * t
        return (x_pos, 0)

    # 设置滑动位置
    clip2_slide = clip2_slide.set_position(slide_position)

    # 转场部分：前一段最后duration秒 + 滑动的后一段
    transition_clip = CompositeVideoClip([
        clip1.subclip(clip1.duration - duration, clip1.duration),
        clip2_slide
    ], size=(w, h))
    transition_clip.duration = duration

    # 后一段的剩余部分
    clip2_remaining = clip2.subclip(duration)

    return clip1_end, transition_clip, clip2_remaining


def add_wipe_transition(clip1: VideoFileClip, clip2: VideoFileClip, duration: float):
    """
    擦除转场（从左到右擦除显示后一段）- 兼容所有MoviePy版本
    不使用mask_color，改用基础的numpy创建遮罩
    """
    # 确保clip1有足够的时长
    if clip1.duration <= duration:
        duration = clip1.duration * 0.5
        logger.warning(f"转场时长超过视频长度，自动调整为: {duration}秒")

    # 前一段保留到转场前
    clip1_end = clip1.subclip(0, clip1.duration - duration)

    # 获取视频尺寸
    w, h = clip1.size

    # 创建擦除效果的转场片段
    clip2_wipe = clip2.subclip(0, duration)

    # 手动创建擦除遮罩（兼容所有MoviePy版本）
    def make_wipe_mask(t):
        """生成擦除遮罩：t从0到duration，遮罩从全黑到全白"""
        # 创建渐变数组
        mask = np.zeros((h, w), dtype=np.float32)
        # 计算当前擦除位置
        wipe_pos = int((w / duration) * t)
        # 左侧为1（显示），右侧为0（隐藏）
        mask[:, :wipe_pos] = 1.0
        return mask

    # 创建遮罩视频
    mask_clip = VideoClip(make_frame=make_wipe_mask, duration=duration, ismask=True)
    mask_clip.size = (w, h)

    # 应用遮罩到第二段视频
    clip2_wipe = clip2_wipe.set_mask(mask_clip)

    # 转场部分：前一段最后duration秒 + 擦除的后一段
    transition_clip = CompositeVideoClip([
        clip1.subclip(clip1.duration - duration, clip1.duration),
        clip2_wipe
    ], size=(w, h))
    transition_clip.duration = duration

    # 后一段的剩余部分
    clip2_remaining = clip2.subclip(duration)

    return clip1_end, transition_clip, clip2_remaining


def apply_transition(clip1: VideoFileClip, clip2: VideoFileClip, transition_type: str, duration: float):
    """
    应用指定类型的转场效果
    返回值：处理后的视频片段列表
    """
    if transition_type == "crossfade":
        clip1_end, clip2_start = add_crossfade_transition(clip1, clip2, duration)
        return [clip1_end, clip2_start]
    elif transition_type == "slide":
        clip1_end, transition_clip, clip2_remaining = add_slide_transition(clip1, clip2, duration)
        return [clip1_end, transition_clip, clip2_remaining]
    elif transition_type == "wipe":
        clip1_end, transition_clip, clip2_remaining = add_wipe_transition(clip1, clip2, duration)
        return [clip1_end, transition_clip, clip2_remaining]
    else:
        logger.warning(f"未知转场类型 {transition_type}，使用默认淡入淡出")
        clip1_end, clip2_start = add_crossfade_transition(clip1, clip2, duration)
        return [clip1_end, clip2_start]


# ==================== 主拼接函数 ====================
def concatenate_videos_with_smooth_transition(
        input_paths: List[str],
        output_path: str,
        transition_type: str = "crossfade",
        transition_duration: float = 0.5
):
    """
    稳定的视频拼接+平滑过渡实现
    步骤：1. 标准化所有视频到临时文件 2. 加载标准化视频 3. 添加转场 4. 拼接
    """
    if len(input_paths) < 2:
        raise VideoConcatenationError("至少需要2个视频片段")

    # 1. 验证输入文件
    for path in input_paths:
        if not os.path.exists(path):
            raise VideoConcatenationError(f"文件不存在: {path}")

    # 2. 确定目标分辨率
    target_res = TARGET_RESOLUTION or get_max_resolution(input_paths)
    logger.info(f"目标分辨率: {target_res[0]}x{target_res[1]}")
    logger.info(f"转场配置: {transition_type} ({transition_duration}秒)")

    # 3. 标准化所有视频到临时文件
    normalized_paths = []
    for i, path in enumerate(input_paths):
        temp_path = os.path.join(TEMP_DIR, f"normalized_{i}.mp4")
        logger.info(f"标准化视频 {i + 1}: {path} -> {temp_path}")
        normalize_video_to_file(path, temp_path, target_res)
        normalized_paths.append(temp_path)

    # 4. 加载标准化后的视频
    clips = []
    for path in normalized_paths:
        clip = VideoFileClip(path, audio=True)
        clips.append(clip)

    # 5. 准备带转场的片段列表
    final_clips = [clips[0]]

    # 处理每一段视频的转场
    for i in range(1, len(clips)):
        # 获取当前和前一段视频
        prev_clip = final_clips[-1]
        curr_clip = clips[i]

        # 移除最后一个片段（替换为带转场的版本）
        final_clips.pop()

        # 应用指定类型的转场
        transition_segments = apply_transition(
            prev_clip, curr_clip, transition_type, transition_duration
        )

        # 添加转场后的片段
        final_clips.extend(transition_segments)

    # 6. 拼接所有片段
    logger.info(f"开始拼接视频（{transition_type}转场）")
    final_clip = concatenate_videoclips(final_clips, method="chain")

    # 7. 导出最终视频
    final_clip.write_videofile(
        output_path,
        codec="libx264",
        audio_codec="aac",
        fps=30,
        preset="medium",
        logger=None,
        verbose=False
    )

    # 8. 释放所有资源
    final_clip.close()
    for clip in clips:
        clip.close()

    logger.info(f"视频拼接完成: {output_path}")


# ==================== 辅助函数 ====================
def get_video_info(video_path: str) -> Dict[str, Any]:
    """获取视频信息"""
    if not os.path.exists(video_path):
        return {"error": "文件不存在", "path": video_path}

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return {"error": "无法打开视频", "path": video_path}

    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration = frame_count / fps if fps > 0 else 0
        size_mb = os.path.getsize(video_path) / (1024 * 1024)

        return {
            "path": video_path,
            "resolution": f"{w}x{h}",
            "fps": round(fps, 2),
            "duration_seconds": round(duration, 2),
            "file_size_mb": round(size_mb, 2),
            "error": None
        }
    finally:
        cap.release()


# ==================== 测试函数 ====================
def test_concatenate_video_step():
    """测试函数"""
    test_dir = f"video_concat_add_trans_test_{TRANSITION_TYPE}"
    ctx = RunContext(base_dir=test_dir)

    # 测试视频路径
    test_segments = [
        r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step4_i2v_segment_1.mp4",
        r"D:\download\gen_video_poc\gen_video\outputs\run_20260303_091423_b0817a12\artifacts\step6_r2v_segment_2.mp4",
    ]

    # 打印分段信息
    print("=" * 60)
    print("各视频分段参数:")
    print("=" * 60)
    total_duration = 0
    for i, path in enumerate(test_segments, 1):
        info = get_video_info(path)
        print(f"\n分段 {i}:")
        for k, v in info.items():
            print(f"  {k}: {v}")
        if info["error"] is None:
            total_duration += info["duration_seconds"]

    # 执行拼接 - 支持传入自定义转场参数
    step = ConcatenateVideoStep()
    step_input = ConcatenateVideoInput(
        segment_paths=test_segments,
        transition_type=TRANSITION_TYPE,  # 使用配置的转场类型
        transition_duration=TRANSITION_DURATION  # 使用配置的转场时长
    )
    step_output = step._run(ctx, step_input)

    # 打印结果
    print("\n" + "=" * 60)
    print("最终视频参数（带平滑过渡）:")
    print("=" * 60)
    final_info = get_video_info(step_output.final_video_path)
    for k, v in final_info.items():
        print(f"  {k}: {v}")

    print("\n" + "=" * 60)
    print("拼接统计:")
    print("=" * 60)
    print(f"分段数量: {len(test_segments)}")
    print(f"预期总时长: {round(total_duration, 2)} 秒")
    print(f"实际总时长: {final_info['duration_seconds']} 秒")
    print(f"转场类型: {TRANSITION_TYPE}")
    print(f"转场时长: {TRANSITION_DURATION}秒")
    print(f"输出路径: {step_output.final_video_path}")

    return step_output.final_video_path


# 运行测试
if __name__ == "__main__":
    # 检查依赖
    try:
        import cv2
        import subprocess

        # 检查ffmpeg是否可用（如果注释掉，确保已配置环境变量或修改ffmpeg路径）
        subprocess.run(['ffmpeg', '-version'], capture_output=True, check=True)
    except ImportError:
        print("请安装依赖: pip install opencv-python numpy")
        exit(1)
    except subprocess.CalledProcessError:
        print("错误：未找到ffmpeg，请先安装ffmpeg并添加到系统PATH")
        print("下载地址：https://ffmpeg.org/download.html")
        exit(1)
    except FileNotFoundError:
        print("错误：未找到ffmpeg.exe，请配置环境变量或修改代码中的ffmpeg路径")
        exit(1)

    try:
        final_path = test_concatenate_video_step()
        print(f"\n✅ 测试完成！视频路径: {final_path}")
    except Exception as e:
        logger.error(f"测试失败: {str(e)}", exc_info=True)
        raise