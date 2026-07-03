import asyncio
import json
import re
import aiohttp
import requests
from openai import OpenAI

from .config.settings import (
    DASHSCOPE_API_KEY, VL_API_URL, VIDEO_API_URL,
    TASK_QUERY_URL, MODEL_VL, MODEL_I2V,
    SHOT_TYPE, MODEL_R2V, DEFAULT_SEED
)
from .utils.base64_util import image_to_base64, estimate_duration


# =============================
# OpenAI 客户端
# =============================
client = OpenAI(
    api_key=DASHSCOPE_API_KEY,
    base_url=VL_API_URL
)


# =============================
# 工具函数：上传文件获取公网URL
# ⚠️ 这里写示例，你替换成自己的OSS上传逻辑
# =============================
def upload_to_oss(local_path: str) -> str:
    """
    你需要替换成真实的OSS/S3上传逻辑
    返回公网可访问URL
    """
    print(f"模拟上传文件: {local_path}")
    return f"https://your-oss-domain.com/{local_path.split('/')[-1]}"


# =============================
# Step1: VL生成讲解文本
# =============================
def generate_chart_text(image_path: str):
    image_base64 = image_to_base64(image_path)

    prompt = """
    你是一名专业数据分析数字人视频脚本编导。
    请对该图表进行讲解，并按视频分镜输出。
    每段口播控制在 60-75 字之间。
    输出 JSON 数组格式。
    只输出JSON。
    """

    completion = client.chat.completions.create(
        model=MODEL_VL,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/jpeg;base64,{image_base64}"
                        },
                    },
                    {
                        "type": "text",
                        "text": prompt
                    },
                ],
            }
        ],
        stream=False,
        extra_body={"enable_thinking": False}
    )

    raw_text = completion.choices[0].message.content

    try:
        scenes = json.loads(raw_text)
    except:
        json_match = re.search(r"\[.*\]", raw_text, re.S)
        scenes = json.loads(json_match.group())

    return scenes


# =============================
# 视频生成类
# =============================
class WanVideoGenerator:

    def __init__(self):
        self.headers = {
            "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable"
        }

    async def submit_task(
        self,
        session,
        model_name,
        text,
        image_base64=None,
        reference_urls=None
    ):

        duration = estimate_duration(text)

        # =============================
        # I2V
        # =============================
        if model_name == MODEL_I2V:

            payload = {
                "model": MODEL_I2V,
                "input": {
                    "prompt": f"""
                    生成一个专业图表讲解数字人视频。
                    口播内容：
                    {text}
                    必须严格逐字朗读。
                    """,
                    "img_url": f"data:image/png;base64,{image_base64}"
                },
                "parameters": {
                    "size": "1280*720",
                    "duration": duration,
                    "shot_type": SHOT_TYPE,
                    "audio": True,
                    "seed": DEFAULT_SEED,
                }
            }

        # =============================
        # R2V
        # =============================
        elif model_name == MODEL_R2V:

            payload = {
                "model": MODEL_R2V,
                "input": {
                    "prompt": f"""
                    基于参考素材生成新视频。
                    保持人物、背景、镜头、光线一致。
                    仅修改口播内容：
                    {text}
                    """,
                    "reference_urls": reference_urls
                },
                "parameters": {
                    "size": "1280*720",
                    "duration": duration,
                    "shot_type": SHOT_TYPE,
                    "audio": True,
                    "seed": DEFAULT_SEED
                }
            }

        async with session.post(VIDEO_API_URL, headers=self.headers, json=payload) as resp:
            data = await resp.json()

            if "output" not in data:
                raise Exception(f"视频提交失败: {data}")

            return data["output"]["task_id"]

    async def query_task(self, session, task_id):

        while True:
            async with session.get(
                TASK_QUERY_URL.format(task_id),
                headers={"Authorization": f"Bearer {DASHSCOPE_API_KEY}"}
            ) as resp:

                result = await resp.json()
                status = result["output"]["task_status"]

                if status == "SUCCEEDED":
                    return result["output"]["video_url"]

                if status == "FAILED":
                    raise Exception(f"视频生成失败: {result}")

            await asyncio.sleep(8)

    async def generate_one(
        self,
        model_name,
        text,
        index,
        image_base64=None,
        reference_urls=None
    ):

        async with aiohttp.ClientSession() as session:

            task_id = await self.submit_task(
                session=session,
                model_name=model_name,
                text=text,
                image_base64=image_base64,
                reference_urls=reference_urls
            )

            video_url = await self.query_task(session, task_id)

            save_path = f"segment_{index}.mp4"
            r = requests.get(video_url)

            with open(save_path, "wb") as f:
                f.write(r.content)

            print(f"子视频下载完成: {save_path}")

            return save_path, video_url


# =============================
# 主流程
# =============================
async def main_pipeline(image_path, avatar_local_path):

    scenes = [
        {
            "scene": 1,
            "text": "大家好，这是一张月度销售额趋势图。横轴为1至12月，纵轴为销售额，整体呈现波动上升趋势。"
        },
        {
            "scene": 2,
            "text": "从数据可以看出，下半年销售额明显高于上半年，增长趋势较为明显。"
        }
    ]

    generator = WanVideoGenerator()

    image_base64 = image_to_base64(image_path)

    # =============================
    # 1️⃣ 生成 I2V 基准视频
    # =============================
    first_scene = scenes[0]

    first_local_path, first_video_url = await generator.generate_one(
        model_name=MODEL_I2V,
        text=first_scene["text"],
        index=first_scene["scene"],
        image_base64=image_base64
    )

    print("基准视频URL:", first_video_url)

    # =============================
    # 2️⃣ 上传原始图片 + 数字人图片
    # =============================
    chart_image_url = upload_to_oss(image_path)
    avatar_image_url = upload_to_oss(avatar_local_path)

    # =============================
    # 3️⃣ 构造 reference_urls 列表
    # =============================
    reference_urls = [
        first_video_url,
        chart_image_url,
        avatar_image_url
    ]

    print("R2V 参考素材列表:", reference_urls)

    # =============================
    # 4️⃣ R2V 生成后续视频
    # =============================
    tasks = []

    for scene in scenes[1:]:
        tasks.append(
            generator.generate_one(
                model_name=MODEL_R2V,
                text=scene["text"],
                index=scene["scene"],
                reference_urls=reference_urls
            )
        )

    results = await asyncio.gather(*tasks)

    all_files = [first_local_path] + [r[0] for r in results]

    print("全部视频生成完成:", all_files)


# =============================
# 入口
# =============================
if __name__ == "__main__":

    local_chart_image = r"D:\download\chart.jpg"
    local_avatar_image = r"D:\download\digital_human.png"

    asyncio.run(main_pipeline(local_chart_image, local_avatar_image))