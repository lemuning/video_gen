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

# 创建日志记录器
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


# ==================== 核心配置 ====================
# 分辨率配置
TARGET_RESOLUTION = None  # None=自动适配最大分辨率，或指定 (width, height)
FILL_COLOR = (0, 0, 0)  # 背景填充色（RGB）

# 转场配置
TRANSITION_DURATION = 0.5  # 转场时长（秒）
TRANSITION_TYPE = "slide"  # 可选：crossfade(淡入淡出) / slide(滑动) / wipe(擦除)
# crossfade 淡入淡出（最稳定）/ slide 滑动（后一段从右侧滑入）/ wipe 擦除（从左到右擦除）

# 临时文件配置
TEMP_DIR = "temp_normalized_videos"



class VideoConcatenationError(Exception):
    """自定义的视频拼接错误"""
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
