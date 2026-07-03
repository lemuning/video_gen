import base64


def image_to_base64(image_path: str) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")

def estimate_duration(text: str):
    seconds = int(len(text) / 7)
    return min(max(seconds, 4), 10)

def local_image_to_data_url(image_path: str) -> str:
    """
    将本地图片转成 data:image/...;base64 URL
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
        raise ValueError("不支持的图片格式")

    return f"data:{mime};base64,{base64_data}"

def build_reference_urls(
    video_url: str,
    chart_image_path: str,
    avatar_image_path: str
) -> list:
    """
    自动构造 R2V 参考素材列表
    """

    chart_data_url = local_image_to_data_url(chart_image_path)
    avatar_data_url = local_image_to_data_url(avatar_image_path)

    reference_urls = [
        video_url,         # I2V生成的视频
        chart_data_url,    # 图表图片
        avatar_data_url    # 数字人图片
    ]

    return reference_urls
