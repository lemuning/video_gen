import asyncio
import base64

import aiohttp
import requests
from openai import OpenAI

from app import build_reference_urls, image_to_base64, estimate_duration
from config import (
    DASHSCOPE_API_KEY, VL_API_URL,
    VIDEO_API_URL, TASK_QUERY_URL,
    MODEL_I2V,
    SHOT_TYPE, MODEL_R2V,
    DEFAULT_SEED
)

# =============================
# OpenAI Client
# =============================
client = OpenAI(
    api_key="sk-f052e58d676a4b81a23aaee8ea4a3c27",
    base_url=VL_API_URL
)


def image_to_base64(image_path: str) -> str:
    with open(image_path, "rb") as f:
        return base64.b64encode(f.read()).decode("utf-8")


def estimate_duration(text: str):
    seconds = int(len(text) / 7)
    return min(max(seconds, 4), 10)

# =============================
# Step1: 调用VL模型生成讲解文本
# =============================

import json

def generate_chart_text(image_path: str):

    image_base64 = image_to_base64(image_path)

    prompt = f"""
    你是一名专业数据分析数字人视频脚本编导。

    请对该图表进行讲解，并按视频分镜输出。

    严格要求：

    1️ 每段口播控制在 60-75 字之间
    2️ 每段必须独立完整
    3️ 不允许超出 80 字
    4️ 输出 JSON 数组格式：
    [
      {{
        "scene": 1,
        "text": "口播文本"
      }}
    ]

    只输出JSON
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
        extra_body={
            "enable_thinking": False
        }
    )

    raw_text = completion.choices[0].message.content

    print("\nVL原始输出：\n")
    print(raw_text)

    # 🔥 解析JSON
    try:
        scenes = json.loads(raw_text)
    except json.JSONDecodeError:
        # 兼容模型偶尔多输出说明文字的情况
        json_match = re.search(r"\[.*\]", raw_text, re.S)
        if not json_match:
            raise Exception("VL输出无法解析为JSON")

        scenes = json.loads(json_match.group())

    return scenes

# =============================
# 视频生成器
# =============================
class WanVideoGenerator:

    def __init__(self):
        self.headers = {
            "Authorization": f"Bearer sk-f052e58d676a4b81a23aaee8ea4a3c27",
            "Content-Type": "application/json",
            "X-DashScope-Async": "enable"
        }

    async def submit_task(
        self,
        session,
        model_name,
        text,
        image_base64=None,
        reference_urls=None,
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
                    
                    风格要求：
                    - 商务正式
                    - 蓝色科技背景
                    - 中景固定镜头
                    - 轻微自然手势
                    - 自然匀速语气
                    - 不夸张表情
                    - 不改变画面构图
                    
                    口播内容：
                    {text}
                    
                    必须严格逐字朗读，不可改写。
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

            if not reference_urls:
                raise ValueError("R2V 必须提供 reference_urls")

            payload = {
                "model": MODEL_R2V,
                "input": {
                    "prompt": f"""
                                        基于参考视频生成新视频。        
                                        要求：
                                            1️⃣ 数字人形象必须完全一致
                                            2️⃣ 镜头角度完全一致
                                            3️⃣ 背景风格完全一致
                                            4️⃣ 光线一致
                                            5️⃣ 服装一致
                                            6️⃣ 表情风格一致
                                            7️⃣ 仅修改口播内容        
                                        新口播内容：
                                            {text}
                                        禁止改变画面构图。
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

        else:
            raise ValueError("未知模型类型")

        async with session.post(
            VIDEO_API_URL,
            headers=self.headers,
            json=payload
        ) as resp:

            data = await resp.json()
            print("提交返回:", data)

            if "output" not in data:
                raise Exception(f"视频提交失败: {data}")

            return data["output"]["task_id"]

    async def query_task(self, session, task_id):

        while True:
            async with session.get(
                TASK_QUERY_URL.format(task_id),
                headers={"Authorization": f"Bearer sk-f052e58d676a4b81a23aaee8ea4a3c27"}
            ) as resp:

                result = await resp.json()
                print("查询返回:", result)

                if "output" not in result:
                    raise Exception(f"查询任务异常: {result}")

                status = result["output"].get("task_status")

                print(f"任务 {task_id} 状态: {status}")

                if status == "SUCCEEDED":
                    return result["output"]["video_url"]

                if status == "FAILED":
                    raise Exception(result)

            await asyncio.sleep(6)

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

            print("下载完成:", save_path)

            return save_path, video_url


# =============================
# 主流程
# =============================
async def main_pipeline(image_path, avatar_image_path):

    # scenes = generate_chart_text(image_path)
    # print(scenes)
    scenes = [
        {
            "scene": 1,
            "text": "大家好，这是一张月度销售额趋势图。整体呈现波动上升态势。大家好，这是一张月度销售额趋势图。整体呈现波动上升态势。"
        },
        # {
        #     "scene": 2,
        #     "text": "可以看到下半年销售额明显高于上半年，增长趋势较为稳定。"
        # }
    ]

    generator = WanVideoGenerator()
    image_base64 = image_to_base64(image_path)

    # =============================
    # 1️⃣ I2V 生成基准视频
    # =============================
    first_local_path, first_video_url = await generator.generate_one(
        model_name=MODEL_I2V,
        text=scenes[0]["text"],
        index=scenes[0]["scene"],
        image_base64=image_base64
    )

    print("基准视频URL:", first_video_url)

    # =============================
    # 2️⃣ 自动构造 reference_urls
    # =============================
    reference_urls = build_reference_urls(
        video_url=first_video_url,
        chart_image_path=image_path,
        avatar_image_path=avatar_image_path
    )

    print("自动生成 reference_urls 成功")

    # =============================
    # 3️⃣ R2V 批量生成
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

    print("全部生成完成")

# =============================
# 入口
# =============================
if __name__ == "__main__":

    local_chart_image = r"D:\download\e0fa698c3db5455514d2599405fcc57d-1024x640.jpg"
    local_avatar_image = None

    asyncio.run(
        main_pipeline(
            local_chart_image,
            local_avatar_image
        )
    )


