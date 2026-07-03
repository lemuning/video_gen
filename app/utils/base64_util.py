import base64
import os


def image_to_base64(image_path: str) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def estimate_duration(text: str) -> int:
    # 与你原逻辑保持一致：大约 7 字/秒，且限制上下界
    seconds = int(len(text) / 7)
    return min(max(seconds, 4), 10)


def local_image_to_data_url(image_path: str) -> str:
    """
    将本地图片转成 data:image/...;base64 URL（R2V reference_urls 可直接用）。
    """
    with open(image_path, "rb") as f:
        base64_data = base64.b64encode(f.read()).decode("utf-8")

    ext = image_path.split(".")[-1].lower()
    if ext in ["jpg", "jpeg"]:
        mime = "image/jpeg"
    elif ext == "png":
        mime = "image/png"
    elif ext == "webp":
        mime = "image/webp"
    else:
        raise ValueError(f"不支持的图片格式: {ext}")

    return f"data:{mime};base64,{base64_data}"


def build_reference_urls(video_url: str, chart_image_path: str | None = None, avatar_image_path: str | None = None) -> list[str]:
    """
    自动构造 R2V 参考素材列表：
    - I2V 生成的视频 URL
    - 图表图片 data_url（可选）
    - 数字人图片 data_url（可选）
    """
    reference_urls: list[str] = []
    if video_url:
        reference_urls.append(video_url)
    if chart_image_path and os.path.exists(chart_image_path):
        reference_urls.append(local_image_to_data_url(chart_image_path))
    if avatar_image_path and os.path.exists(avatar_image_path):
        reference_urls.append(local_image_to_data_url(avatar_image_path))
    return reference_urls


import requests
from PIL import Image
from io import BytesIO


def check_image_dimensions(image_url):
    """检查图片尺寸是否在 240-8000 像素范围内"""
    try:
        # 请求图片资源
        response = requests.get(image_url, timeout=10)
        response.raise_for_status()

        # 解析图片尺寸
        img = Image.open(BytesIO(response.content))
        width, height = img.size

        # 验证尺寸范围
        if not (240 <= width <= 8000 and 240 <= height <= 8000):
            raise ValueError(
                f"图片尺寸({width}x{height})超出范围，要求240-8000像素"
            )

        print(f"图片尺寸验证通过：{width}x{height}")
        return width, height

    except Exception as e:
        print(f"图片验证失败：{str(e)}")
        raise


# 使用示例
# image_url = "http://ds-restful-api-bj-prod.oss-cn-beijing.aliyuncs.com/..."
# check_image_dimensions(image_url)

