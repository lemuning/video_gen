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
from moviepy.video.VideoClip import ImageClip

# 创建日志记录器
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')


# ==================== 核心配置 ====================
# 分辨率配置
TARGET_RESOLUTION = (1280, 720)  # None=自动适配最大分辨率，或指定 (width, height)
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

def add_chart_to_video(video_path: str, chart_image_path: str, output_video_path: str):
    """
    在视频的水平40%-90%区域垂直居中放置图表

    :param video_path: 输入视频路径
    :param chart_image_path: 图表图片路径
    :param output_video_path: 输出处理后的视频路径
    """
    # 加载视频和图表
    video_clip = VideoFileClip(video_path)
    chart_image = ImageClip(chart_image_path)

    # 获取视频的宽度和高度
    video_width, video_height = video_clip.size

    # 设置图表的大小
    chart_width = int(video_width * 0.5)  # 图表宽度为视频宽度的40%
    chart_height = int(chart_image.size[1] * chart_width / chart_image.size[0])  # 保持图表的纵横比

    # 设置图表的垂直居中位置
    chart_image = chart_image.resize(width=chart_width, height=chart_height)
    chart_x = int(video_width * 0.4)  # 水平起始位置 40%
    chart_y = int((video_height - chart_height) / 2)  # 垂直居中

    # 设置图表的位置
    chart_image = chart_image.set_position((chart_x, chart_y)).set_duration(video_clip.duration)

    # 使用 CompositeVideoClip 将视频和图表合成
    final_clip = CompositeVideoClip([video_clip, chart_image])

    # 输出处理后的视频
    final_clip.write_videofile(output_video_path, codec="libx264", fps=video_clip.fps)
    logger.info(f"处理后的视频已保存到 {output_video_path}")


# ==================== 主拼接函数 ====================
def concatenate_videos_with_smooth_transition(
        input_paths: List[str],
        output_path: str,
        transition_type: str = "crossfade",
        transition_duration: float = 0.5,
        chart_image_path: str = None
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

    # 7. 如果有图表路径，添加图表
    if chart_image_path:
        final_video_path = f"final_with_chart_{output_path}"
        add_chart_to_video(final_clip.filename, chart_image_path, final_video_path)
        logger.info(f"视频拼接和图表合成完成，保存至: {final_video_path}")
    else:
        final_clip.write_videofile(
            output_path,
            codec="libx264",
            audio_codec="aac",
            fps=30,
            preset="medium",
            logger=None,
            verbose=False,
            threads=2
        )

    # 7. 导出最终视频
    # final_clip.write_videofile(
    #     output_path,
    #     codec="libx264",
    #     audio_codec="aac",
    #     fps=30,
    #     preset="medium",
    #     logger=None,
    #     verbose=False,
    #     threads=2
    # )

    # 8. 释放所有资源
    final_clip.close()
    for clip in clips:
        clip.close()

    logger.info(f"视频拼接完成: {output_path}")


import os
import tempfile
import logging
from dataclasses import dataclass
from typing import List, Any, Dict, Tuple, Optional
import cv2
import numpy as np
from moviepy.editor import (
    VideoFileClip,
    concatenate_videoclips,
    CompositeVideoClip,
    VideoClip,
    ImageClip,  # 修复：添加缺失的导入
    vfx
)

# 创建日志记录器
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# ==================== 核心配置 ====================
# 分辨率配置
TARGET_RESOLUTION = (1280, 720)  # None=自动适配最大分辨率，或指定 (width, height)
FILL_COLOR = (0, 0, 0)  # 背景填充色（RGB）

# 转场配置
TRANSITION_DURATION = 2  # 转场时长（秒）
TRANSITION_TYPE = "slide"  # 可选：crossfade(淡入淡出) / slide(滑动) / wipe(擦除)
# crossfade 淡入淡出（最稳定）/ slide 滑动（后一段从右侧滑入）/ wipe 擦除（从左到右擦除）

# 临时文件配置
TEMP_DIR = "temp_normalized_videos"

# 创建临时目录（确保存在）
os.makedirs(TEMP_DIR, exist_ok=True)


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
    # 修复1：强制转换为浮点数并校验
    duration = float(duration)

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
    # 修复2：强制转换为浮点数并添加安全校验
    try:
        duration = float(duration)
    except (ValueError, TypeError):
        logger.warning(f"无效的转场时长 {duration}，使用默认值 0.5 秒")
        duration = 0.5

    # 确保clip1有足够的时长（修复核心错误）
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
    # 修复3：强制转换为浮点数
    duration = float(duration)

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
    # 修复4：统一转换duration为浮点数
    try:
        duration = float(duration)
    except (ValueError, TypeError):
        logger.error(f"转场时长转换失败: {duration}，使用默认值 0.5 秒")
        duration = 0.5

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


def add_chart_to_video(video_path: str, chart_image_path: str, output_video_path: str):
    """
    在视频的水平40%-90%区域垂直居中放置图表

    :param video_path: 输入视频路径
    :param chart_image_path: 图表图片路径
    :param output_video_path: 输出处理后的视频路径
    """
    # 检查 output_video_path 是否为 None
    if output_video_path is None:
        raise ValueError("输出视频路径不能为空")

    # 加载视频和图表
    video_clip = VideoFileClip(video_path)
    chart_image = ImageClip(chart_image_path)

    # 获取视频的宽度和高度
    video_width, video_height = video_clip.size

    # 设置图表的大小
    chart_width = int(video_width * 0.5)  # 图表宽度为视频宽度的40%
    chart_height = int(chart_image.size[1] * chart_width / chart_image.size[0])  # 保持图表的纵横比

    # 设置图表的垂直居中位置
    chart_image = chart_image.resize(width=chart_width, height=chart_height)
    chart_x = int(video_width * 0.4)  # 水平起始位置 40%
    chart_y = int((video_height - chart_height) / 2)  # 垂直居中

    # 设置图表的位置
    chart_image = chart_image.set_position((chart_x, chart_y)).set_duration(video_clip.duration)

    # 使用 CompositeVideoClip 将视频和图表合成
    final_clip = CompositeVideoClip([video_clip, chart_image])

    # 输出处理后的视频
    final_clip.write_videofile(output_video_path, codec="libx264", fps=video_clip.fps)
    logger.info(f"处理后的视频已保存到 {output_video_path}")

    # 释放资源
    video_clip.close()
    chart_image.close()
    final_clip.close()

# ==================== 主拼接函数 ====================
def concatenate_videos_with_smooth_transition(
        input_paths: List[str],
        chart_image_path: Optional[str] = None,
        transition_type: str = "crossfade",
        output_path: str = None,
transition_duration: float = TRANSITION_DURATION,  # 修复5：添加默认值
        ):
    """
    稳定的视频拼接+平滑过渡实现
    步骤：1. 标准化所有视频到临时文件 2. 加载标准化视频 3. 添加转场 4. 拼接

    :param input_paths: 输入视频路径列表
    :param output_path: 输出视频路径
    :param transition_type: 转场类型（crossfade/slide/wipe）
    :param transition_duration: 转场时长（秒）
    :param chart_image_path: 图表图片路径（可选）
    """
    # 检查 output_path 是否为 None
    if output_path is None:
        raise ValueError("输出视频路径不能为空")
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

    # 7. 如果有图表路径，添加图表
    if chart_image_path and os.path.exists(chart_image_path):
        # 修复6：修复临时文件路径问题
        temp_final_path = tempfile.mktemp(suffix='.mp4', dir=TEMP_DIR)
        final_clip.write_videofile(
            temp_final_path,
            codec="libx264",
            audio_codec="aac",
            fps=30,
            preset="medium",
            logger=None,
            verbose=False,
            threads=2
        )
        # 添加图表
        add_chart_to_video(temp_final_path, chart_image_path, output_path)
        # 删除临时文件
        os.remove(temp_final_path)
        logger.info(f"视频拼接和图表合成完成，保存至: {output_path}")
    else:
        # 直接导出最终视频
        final_clip.write_videofile(
            output_path,
            codec="libx264",
            audio_codec="aac",
            fps=30,
            preset="medium",
            logger=None,
            verbose=False,
            threads=2
        )
        logger.info(f"视频拼接完成: {output_path}")

    # 8. 释放所有资源
    final_clip.close()
    for clip in clips:
        clip.close()

    # 清理临时文件（可选）
    # for path in normalized_paths:
    #     os.remove(path)



    #################################
    import os
    import tempfile
    import logging
    import time
    import subprocess
    from typing import List, Optional, Tuple
    import cv2
    import numpy as np
    from moviepy.editor import (
        VideoFileClip,
        concatenate_videoclips,
        CompositeVideoClip,
        ImageClip,
        AudioClip
    )

    # 创建日志记录器
    logger = logging.getLogger(__name__)
    logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

    # ==================== 核心配置 ====================
    TARGET_RESOLUTION = (1280, 720)
    FILL_COLOR = (0, 0, 0)
    TRANSITION_DURATION = 2.0
    TRANSITION_TYPE = "crossfade"
    TEMP_DIR = os.path.abspath("temp_normalized_videos")
    os.makedirs(TEMP_DIR, exist_ok=True)

    # FFmpeg配置（关键：指定视频格式）
    FFMPEG_CONFIG = {
        'video_codec': 'libx264',
        'audio_codec': 'aac',
        'pix_fmt': 'yuv420p',
        'preset': 'medium',
        'crf': '23',
        'threads': 2
    }

    class VideoConcatenationError(Exception):
        """自定义的视频拼接错误"""
        pass

    # ==================== 核心工具函数 ====================
    def validate_file_path(file_path: str, expected_ext: List[str]) -> str:
        """
        验证文件路径有效性，确保扩展名正确
        """
        if not file_path or not isinstance(file_path, str):
            raise ValueError(f"无效的文件路径: {file_path}")

        # 获取扩展名
        ext = os.path.splitext(file_path)[1].lower()
        if ext not in expected_ext:
            raise ValueError(
                f"文件格式错误！期望: {expected_ext}，实际: {ext} (路径: {file_path})"
            )

        # 确保输出目录存在
        output_dir = os.path.dirname(file_path)
        os.makedirs(output_dir, exist_ok=True)

        return os.path.abspath(file_path)

    def validate_video_file(video_path: str) -> bool:
        """验证视频文件是否有效"""
        try:
            cap = cv2.VideoCapture(video_path)
            if not cap.isOpened() or cap.get(cv2.CAP_PROP_FRAME_COUNT) < 1:
                return False
            cap.release()

            # 快速验证MoviePy兼容性
            with VideoFileClip(video_path) as clip:
                return clip.duration > 0.1
        except Exception as e:
            logger.warning(f"视频验证失败 {video_path}: {e}")
            return False

    def normalize_video_to_file(input_path: str, output_path: str, target_size: Tuple[int, int]):
        """标准化视频到指定分辨率"""
        # 强制验证输出路径为视频格式
        output_path = validate_file_path(output_path, ['.mp4'])

        clip = VideoFileClip(input_path, audio=True)
        clip_w, clip_h = clip.size
        target_w, target_h = target_size
        scale = min(target_w / clip_w, target_h / clip_h)
        new_w, new_h = int(clip_w * scale), int(clip_h * scale)
        x = (target_w - new_w) // 2
        y = (target_h - new_h) // 2

        # 增强FFmpeg命令
        ffmpeg_cmd = [
            'ffmpeg', '-y', '-i', input_path,
            '-vf', f"scale={new_w}:{new_h},pad={target_w}:{target_h}:{x}:{y}:black",
            '-c:a', FFMPEG_CONFIG['audio_codec'],
            '-c:v', FFMPEG_CONFIG['video_codec'],
            '-pix_fmt', FFMPEG_CONFIG['pix_fmt'],
            '-preset', FFMPEG_CONFIG['preset'],
            '-crf', FFMPEG_CONFIG['crf'],
            output_path
        ]

        result = subprocess.run(ffmpeg_cmd, capture_output=True, text=True)
        if result.returncode != 0:
            raise VideoConcatenationError(f"视频标准化失败: {result.stderr}")

        # 等待文件写入完成
        time.sleep(1)
        if not validate_video_file(output_path):
            raise VideoConcatenationError(f"标准化视频无效: {output_path}")

        clip.close()

    def add_padding_to_clip(clip, padding_duration=1.0):
        """为视频添加末尾填充"""
        if clip.duration <= 0.1:
            return clip

        padding_duration = min(float(padding_duration), clip.duration * 0.3)

        # 获取最后一帧（安全时间点）
        last_frame_time = max(0, clip.duration - 0.5)
        last_frame = clip.get_frame(last_frame_time)

        # 创建静态帧
        padding_clip = ImageClip(last_frame).set_duration(padding_duration)
        padding_clip = padding_clip.set_fps(clip.fps)

        # 添加静音音频
        if clip.audio is not None:
            silence = AudioClip(lambda t: np.zeros((2,)), duration=padding_duration, fps=44100)
            padding_clip = padding_clip.set_audio(silence)

        return concatenate_videoclips([clip, padding_clip])

    def apply_transition(clip1: VideoFileClip, clip2: VideoFileClip, transition_type: str, duration: float):
        """应用转场效果"""
        duration = float(duration)
        safe_duration = min(duration, clip1.duration * 0.5, clip2.duration * 0.5)

        if safe_duration <= 0.1:
            return [clip1, clip2]

        if transition_type == "crossfade":
            clip1_end = clip1.subclip(0, clip1.duration - safe_duration).crossfadeout(safe_duration)
            clip2_start = clip2.crossfadein(safe_duration)
            return [clip1_end, clip2_start]

        elif transition_type == "slide":
            clip1_end = clip1.subclip(0, clip1.duration - safe_duration)
            w, h = clip1.size

            def slide_pos(t):
                return (w - (w / safe_duration) * t, 0)

            slide_clip = clip2.subclip(0, safe_duration).set_position(slide_pos)
            transition_clip = CompositeVideoClip([
                clip1.subclip(clip1.duration - safe_duration, clip1.duration),
                slide_clip
            ], size=(w, h))
            transition_clip.duration = safe_duration

            clip2_remaining = clip2.subclip(safe_duration)
            return [clip1_end, transition_clip, clip2_remaining]

        else:
            return apply_transition(clip1, clip2, "crossfade", safe_duration)

    # def add_chart_to_video(video_path: str, chart_image_path: str, output_video_path: str):
    #     """将图表添加到视频（终极稳定版）"""
    #     # 严格验证输入
    #     video_path = validate_file_path(video_path, ['.mp4'])
    #     chart_image_path = validate_file_path(chart_image_path, ['.png', '.jpg', '.jpeg'])
    #     output_video_path = validate_file_path(output_video_path, ['.mp4'])
    #
    #     if not validate_video_file(video_path):
    #         raise VideoConcatenationError(f"源视频无效: {video_path}")
    #
    #     # 加载视频和图表
    #     video_clip = VideoFileClip(video_path)
    #     chart_clip = ImageClip(chart_image_path)
    #
    #     # 计算图表尺寸和位置
    #     video_w, video_h = video_clip.size
    #     chart_w = int(video_w * 0.5)
    #     chart_h = int(chart_clip.size[1] * chart_w / chart_clip.size[0])
    #
    #     # 调整图表
    #     chart_clip = chart_clip.resize(width=chart_w, height=chart_h)
    #     chart_x = int(video_w * 0.4)
    #     chart_y = int((video_h - chart_h) / 2)
    #     chart_clip = chart_clip.set_position((chart_x, chart_y)).set_duration(video_clip.duration)
    #
    #     # 合成视频
    #     final_clip = CompositeVideoClip([video_clip, chart_clip])
    #
    #     # 稳定导出（禁用多线程避免pipe错误）
    #     final_clip.write_videofile(
    #         output_video_path,
    #         codec=FFMPEG_CONFIG['video_codec'],
    #         audio_codec=FFMPEG_CONFIG['audio_codec'],
    #         fps=video_clip.fps,
    #         threads=1,  # 关键：单线程避免pipe broken
    #         logger=None,
    #         verbose=False,
    #         ffmpeg_params=['-pix_fmt', FFMPEG_CONFIG['pix_fmt']]
    #     )
    #
    #     # 释放资源
    #     video_clip.close()
    #     chart_clip.close()
    #     final_clip.close()

    # ==================== 主拼接函数（终极稳定版） ====================
    def add_chart_to_video(video_path: str, chart_image_path: str, output_video_path: str):
        """
        在视频的水平40%-90%区域垂直居中放置图表

        :param video_path: 输入视频路径
        :param chart_image_path: 图表图片路径
        :param output_video_path: 输出处理后的视频路径
        """
        # 加载视频和图表
        video_clip = VideoFileClip(video_path)
        chart_image = ImageClip(chart_image_path)

        # 获取视频的宽度和高度
        video_width, video_height = video_clip.size

        # 设置图表的大小
        chart_width = int(video_width * 0.5)  # 图表宽度为视频宽度的40%
        chart_height = int(chart_image.size[1] * chart_width / chart_image.size[0])  # 保持图表的纵横比

        # 设置图表的垂直居中位置
        chart_image = chart_image.resize(width=chart_width, height=chart_height)
        chart_x = int(video_width * 0.4)  # 水平起始位置 40%
        chart_y = int((video_height - chart_height) / 2)  # 垂直居中

        # 设置图表的位置
        chart_image = chart_image.set_position((chart_x, chart_y)).set_duration(video_clip.duration)

        # 使用 CompositeVideoClip 将视频和图表合成
        final_clip = CompositeVideoClip([video_clip, chart_image])

        # 输出处理后的视频
        final_clip.write_videofile(output_video_path, codec="libx264", fps=video_clip.fps)
        logger.info(f"处理后的视频已保存到 {output_video_path}")

    def concatenate_videos_with_smooth_transition(
            input_paths: List[str],
            chart_image_path: Optional[str] = None,
            transition_type: str = "crossfade",
            transition_duration: float = TRANSITION_DURATION,
            output_path: str = None,

    ):
        """
        终极稳定版视频拼接函数
        :param input_paths: 输入视频列表（必须是.mp4）
        :param output_path: 输出视频路径（必须是.mp4，必填）
        :param chart_image_path: 图表图片路径（可选）
        :param transition_type: 转场类型
        :param transition_duration: 转场时长
        """
        # ==================== 1. 严格参数校验 ====================
        # 验证输出路径（核心修复）
        output_path = validate_file_path(output_path, ['.mp4'])

        # 验证输入视频
        if len(input_paths) < 2:
            raise VideoConcatenationError("至少需要2个视频片段")

        for path in input_paths:
            validate_file_path(path, ['.mp4'])
            if not validate_video_file(path):
                raise VideoConcatenationError(f"无效的输入视频: {path}")

        # ==================== 2. 标准化视频 ====================
        target_res = TARGET_RESOLUTION or (1280, 720)
        normalized_paths = []

        for i, path in enumerate(input_paths):
            temp_path = os.path.join(TEMP_DIR, f"norm_{os.urandom(8).hex()}.mp4")
            try:
                normalize_video_to_file(path, temp_path, target_res)
                normalized_paths.append(temp_path)
            except Exception as e:
                # 清理已生成的临时文件
                for p in normalized_paths:
                    if os.path.exists(p):
                        os.remove(p)
                raise VideoConcatenationError(f"标准化视频 {path} 失败: {e}")

        # ==================== 3. 加载并处理视频 ====================
        clips = []
        for path in normalized_paths:
            clip = VideoFileClip(path, audio=True)
            clip = add_padding_to_clip(clip, transition_duration / 2)
            clips.append(clip)

        # ==================== 4. 添加转场 ====================
        final_clips = [clips[0]]
        for i in range(1, len(clips)):
            try:
                prev_clip = final_clips[-1]
                curr_clip = clips[i]
                final_clips.pop()
                transition_segments = apply_transition(
                    prev_clip, curr_clip, transition_type, transition_duration
                )
                final_clips.extend(transition_segments)
            except Exception as e:
                logger.warning(f"转场失败，直接拼接: {e}")
                final_clips.append(curr_clip)

        # ==================== 5. 拼接视频 ====================
        final_clip = concatenate_videoclips(final_clips, method="chain")

        # ==================== 6. 导出视频 ====================
        temp_final_path = None
        try:
            if chart_image_path and os.path.exists(chart_image_path):
                # 创建临时视频文件
                temp_final_path = os.path.join(TEMP_DIR, f"temp_{os.urandom(8).hex()}.mp4")

                # 导出无图表的基础视频
                final_clip.write_videofile(
                    temp_final_path,
                    codec=FFMPEG_CONFIG['video_codec'],
                    audio_codec=FFMPEG_CONFIG['audio_codec'],
                    fps=30,
                    threads=1,  # 关键：单线程
                    logger=None,
                    verbose=False,
                    ffmpeg_params=['-pix_fmt', FFMPEG_CONFIG['pix_fmt']]
                )

                # 添加图表（单独处理，避免格式混淆）
                add_chart_to_video(temp_final_path, chart_image_path, output_path)
                logger.info(f"带图表视频生成完成: {output_path}")

            else:
                # 直接导出最终视频
                final_clip.write_videofile(
                    output_path,
                    codec=FFMPEG_CONFIG['video_codec'],
                    audio_codec=FFMPEG_CONFIG['audio_codec'],
                    fps=30,
                    threads=1,  # 关键：禁用多线程
                    logger=None,
                    verbose=False,
                    ffmpeg_params=['-pix_fmt', FFMPEG_CONFIG['pix_fmt']]
                )
                logger.info(f"视频拼接完成: {output_path}")

        finally:
            # ==================== 7. 清理资源 ====================
            # 释放视频资源
            final_clip.close()
            for clip in clips:
                clip.close()

            # 清理临时文件
            for path in normalized_paths:
                try:
                    if os.path.exists(path):
                        os.remove(path)
                except:
                    pass

            # 清理临时最终文件
            if temp_final_path and os.path.exists(temp_final_path):
                try:
                    os.remove(temp_final_path)
                except:
                    pass

        # 验证最终文件
        if not validate_video_file(output_path):
            raise VideoConcatenationError(f"最终视频无效: {output_path}")

        return output_path