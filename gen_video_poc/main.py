import os
import time
import requests
import base64
from config import DASHSCOPE_API_KEY, VIDEO_API_URL, TASK_QUERY_URL, MODEL_NAME

# =============================
# 工具函数
# =============================

def image_to_base64(image_path: str) -> str:
    """将本地图片转为 base64"""
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def submit_video_task(image_path: str):
    """
    提交视频生成任务
    """
    image_base64 = image_to_base64(image_path)

    headers = {
        "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable"
    }

    prompt = """
    你是一名专业数字人讲解员。
    请对画面中的内容进行详细、生动、专业的讲解，
    语气自然，像在做视频解说。
    """

    payload = {
        "model": MODEL_NAME,
        "input": {
            "prompt": prompt,
            # 本地图片用 base64
            "img_url": f"data:image/png;base64,{image_base64}"
        },
        "parameters": {
            "resolution": "720P",
            "duration": 15,
            "audio": True,
            "shot_type": "single"
        }
    }

    response = requests.post(VIDEO_API_URL, headers=headers, json=payload)
    response.raise_for_status()

    result = response.json()
    print("任务提交成功：", result)

    task_id = result["output"]["task_id"]
    return task_id


def query_task(task_id: str):
    """
    查询任务状态
    """
    headers = {
        "Authorization": f"Bearer {DASHSCOPE_API_KEY}"
    }

    while True:
        response = requests.get(
            TASK_QUERY_URL.format(task_id),
            headers=headers
        )
        response.raise_for_status()

        result = response.json()
        status = result["output"]["task_status"]

        print("当前状态：", status)

        if status == "SUCCEEDED":
            return result
        elif status == "FAILED":
            raise Exception("视频生成失败")

        time.sleep(5)


def download_video(video_url: str, save_path="result.mp4"):
    """
    下载视频
    """
    r = requests.get(video_url)
    with open(save_path, "wb") as f:
        f.write(r.content)

    print("视频下载完成：", save_path)


# =============================
# 主流程
# =============================

if __name__ == "__main__":

    local_image_path = r"D:\download\e0fa698c3db5455514d2599405fcc57d-1024x640.jpg"  # 你的本地图片路径

    # 1️⃣ 提交任务
    task_id = submit_video_task(local_image_path)

    # 2️⃣ 查询结果
    result = query_task(task_id)

    # 3️⃣ 获取视频URL
    video_url = result["output"]["video_url"]

    print("视频地址：", video_url)

    # 4️⃣ 下载视频
    download_video(video_url)