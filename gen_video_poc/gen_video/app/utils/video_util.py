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


def add_chart_to_single_video(video_path: str, chart_image_path: str, output_video_path: str):
    """
    给单个视频片段添加图表（修复 pix_fmt 参数 + 解决文件占用问题）
    """
    # ====================== 强制校验 ======================
    if not chart_image_path or not os.path.exists(chart_image_path):
        raise ValueError(f"❌ 图表不存在！路径：{chart_image_path}")

    if not video_path or not os.path.exists(video_path):
        raise ValueError(f"❌ 视频不存在！路径：{video_path}")

    logger.info(f"✅ 正在为视频添加图表：")
    logger.info(f"   视频：{video_path}")
    logger.info(f"   图表：{chart_image_path}")

    # 加载视频（用with语句确保自动释放）
    with VideoFileClip(video_path) as video_clip:
        video_w, video_h = video_clip.size

        # ====================== 强制加载图片 ======================
        try:
            chart_clip = ImageClip(chart_image_path)
        except Exception as e:
            raise RuntimeError(f"❌ 图片加载失败！请检查路径/格式：{chart_image_path}") from e

        # 图表尺寸计算（增加防零校验）
        chart_w = int(video_w * 0.5)
        if chart_clip.w == 0:
            raise ValueError(f"❌ 图表宽度为0，图片损坏：{chart_image_path}")
        chart_h = int(chart_clip.h * chart_w / chart_clip.w)

        if chart_h <= 0 or chart_w <= 0:
            raise ValueError(f"❌ 图表尺寸计算错误，宽：{chart_w}，高：{chart_h}")

        # 位置计算（垂直居中，水平40%）
        chart_x = int(video_w * 0.4)
        chart_y = (video_h - chart_h) // 2

        # 应用尺寸 + 位置 + 时长
        chart_clip = (
            chart_clip
            .resize(width=chart_w, height=chart_h)
            .set_position((chart_x, chart_y))
            .set_duration(video_clip.duration)
        )

        # ====================== 合成视频 ======================
        final_clip = CompositeVideoClip([
            video_clip,   # 底层：视频
            chart_clip    # 上层：图表
        ], size=(video_w, video_h))

        # ====================== 修复核心：pix_fmt 放到 ffmpeg_params 里 ======================
        try:
            final_clip.write_videofile(
                output_video_path,
                codec="libx264",          # 视频编码
                audio_codec="aac",        # 音频编码
                fps=video_clip.fps,       # 帧率匹配原视频
                threads=1,                # 单线程避免Windows文件占用
                logger=None,              # 关闭冗余日志
                verbose=False,            # 静默模式
                ffmpeg_params=['-pix_fmt', 'yuv420p']  # pix_fmt要放这里！
            )
        finally:
            # 强制释放图表资源（关键：避免文件占用）
            chart_clip.close()
            final_clip.close()

    logger.info(f"✅ 子视频加图表完成：{output_video_path}")

    # 验证输出视频
    if not validate_video_file(output_video_path):
        raise VideoConcatenationError(f"❌ 添加图表后的视频无效：{output_video_path}")


# 替换原有的临时文件清理代码
import time
def safe_remove_file(file_path: str, max_retries: int = 3):
    """安全删除文件，处理Windows占用问题"""
    if not os.path.exists(file_path):
        return
    retries = 0
    while retries < max_retries:
        try:
            os.remove(file_path)
            logger.info(f"✅ 清理临时文件：{file_path}")
            return
        except PermissionError:
            retries += 1
            logger.warning(f"⚠️ 文件被占用，重试删除 {file_path}（{retries}/{max_retries}）")
            time.sleep(0.5)  # 等待0.5秒再重试
    logger.error(f"❌ 无法删除文件（被占用）：{file_path}")

# ==================== 主拼接函数（重构版） ====================
def concatenate_videos_with_smooth_transition(
        input_paths: List[str],
        chart_image_path: Optional[str] = None,
        transition_type: str = "crossfade",
        transition_duration: float = TRANSITION_DURATION,
        output_path: str = None,
):
    """
    重构版：先给每个子视频加图表，再拼接
    :param input_paths: 输入视频列表（必须是.mp4）
    :param output_path: 输出视频路径（必须是.mp4，必填）
    :param chart_image_path: 图表图片路径（可选）
    :param transition_type: 转场类型
    :param transition_duration: 转场时长
    """
    # ==================== 1. 严格参数校验 ====================
    # 验证输出路径
    output_path = validate_file_path(output_path, ['.mp4'])

    # 验证输入视频
    if len(input_paths) < 2:
        raise VideoConcatenationError("至少需要2个视频片段")

    valid_input_paths = []
    for path in input_paths:
        path = validate_file_path(path, ['.mp4'])
        if not validate_video_file(path):
            raise VideoConcatenationError(f"无效的输入视频: {path}")
        valid_input_paths.append(path)

    # ==================== 2. 预处理阶段：标准化 + 加图表 ====================
    target_res = TARGET_RESOLUTION or (1280, 720)
    processed_paths = []  # 存储处理后的子视频（标准化+可选加图表）

    for i, path in enumerate(valid_input_paths):
        # 步骤1：标准化子视频
        norm_path = os.path.join(TEMP_DIR, f"norm_{os.urandom(8).hex()}.mp4")
        try:
            normalize_video_to_file(path, norm_path, target_res)
        except Exception as e:
            # 清理已生成文件
            for p in processed_paths:
                if os.path.exists(p):
                    os.remove(p)
            raise VideoConcatenationError(f"标准化子视频 {path} 失败: {e}")

        # 步骤2：如果有图表，给当前子视频添加图表
        if chart_image_path and os.path.exists(chart_image_path):
            charted_path = os.path.join(TEMP_DIR, f"charted_{os.urandom(8).hex()}.mp4")
            try:
                add_chart_to_single_video(norm_path, chart_image_path, charted_path)
                processed_paths.append(charted_path)
                # 删除标准化的临时文件（节省空间）
                if os.path.exists(norm_path):
                    os.remove(norm_path)
            except Exception as e:
                # 清理临时文件
                for p in processed_paths + [norm_path, charted_path]:
                    if os.path.exists(p):
                        os.remove(p)
                raise VideoConcatenationError(f"给子视频 {path} 添加图表失败: {e}")
        else:
            # 无图表，直接使用标准化后的视频
            processed_paths.append(norm_path)

    # ==================== 3. 加载处理后的子视频 ====================
    clips = []
    for path in processed_paths:
        clip = VideoFileClip(path, audio=True)
        # 添加填充（避免转场时长不足）
        clip = add_padding_to_clip(clip, transition_duration / 2)
        clips.append(clip)

    # ==================== 4. 应用转场并拼接 ====================
    final_clips = [clips[0]]
    for i in range(1, len(clips)):
        try:
            prev_clip = final_clips[-1]
            curr_clip = clips[i]
            final_clips.pop()
            # 应用转场
            transition_segments = apply_transition(
                prev_clip, curr_clip, transition_type, transition_duration
            )
            final_clips.extend(transition_segments)
        except Exception as e:
            logger.warning(f"子视频 {i} 转场失败，直接拼接: {e}")
            final_clips.append(curr_clip)

    # 拼接所有带图表的子视频
    final_clip = concatenate_videoclips(final_clips, method="chain")

    # ==================== 5. 导出最终视频 ====================
    try:
        final_clip.write_videofile(
            output_path,
            codec=FFMPEG_CONFIG['video_codec'],
            audio_codec=FFMPEG_CONFIG['audio_codec'],
            fps=30,
            threads=1,  # 单线程更稳定
            logger=None,
            verbose=False,
            ffmpeg_params=['-pix_fmt', FFMPEG_CONFIG['pix_fmt']]
        )
        logger.info(f"最终视频拼接完成: {output_path}")
    except Exception as e:
        raise VideoConcatenationError(f"导出最终视频失败: {e}")

    # ==================== 6. 清理资源 ====================
    # 释放视频资源
    final_clip.close()
    for clip in clips:
        clip.close()

    # 清理临时文件
    for path in processed_paths:
        safe_remove_file(path)
        # try:
        #     if os.path.exists(path):
        #         os.remove(path)
        # except Exception as e:
        #     logger.warning(f"清理临时文件失败 {path}: {e}")

    # 验证最终文件
    if not validate_video_file(output_path):
        raise VideoConcatenationError(f"最终生成的视频无效: {output_path}")

    return output_path


# ==================== 测试用例 ====================
if __name__ == "__main__":
    # 示例调用
    try:
        # 替换为你的实际视频路径和图表路径
        result_path = concatenate_videos_with_smooth_transition(
            input_paths=["video1.mp4", "video2.mp4", "video3.mp4"],
            chart_image_path="chart.png",  # 可选，注释掉则不加图表
            transition_type="crossfade",
            transition_duration=2.0,
            output_path="final_output.mp4"
        )
        logger.info(f"视频处理完成，最终文件: {result_path}")
    except Exception as e:
        logger.error(f"视频处理失败: {e}", exc_info=True)