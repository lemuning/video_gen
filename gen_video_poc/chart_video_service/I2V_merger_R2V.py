import os
import time
import base64
import asyncio
import aiohttp
import requests
import re
from typing import List

from config import (
    DASHSCOPE_API_KEY,
    VIDEO_API_URL,
    TASK_QUERY_URL,
)

from openai import OpenAI

client = OpenAI(
    api_key="sk-f052e58d676a4b81a23aaee8ea4a3c27",
    base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
)

# =============================
# 全局参数（语速约束）
# =============================

MODEL_VL = "qwen3-vl-plus"
MODEL_VIDEO_I2V = "wan2.6-i2v"
MODEL_VIDEO_R2V = "wan2.6-r2v-flash"

TARGET_SECONDS = 15
MIN_SECONDS = 5
MAX_SECONDS = 15

# =============================
# 基础工具
# =============================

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
            reference_video_url=None
    ):
        # 动态计算数字人视频时长
        duration = estimate_duration(text)

        # =============================
        # I2V 模式
        # =============================
        if model_name == MODEL_VIDEO_I2V:

                        payload = {
                "model": MODEL_VIDEO_I2V,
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
                    "shot_type": "single",
                    "audio": True,
                    "seed": 1234
                }
            }

        # =============================
        # R2V 模式
        # =============================
        elif model_name == MODEL_VIDEO_R2V:

            payload = {
                "model": MODEL_VIDEO_R2V,
                "input": {
                    # "prompt": f"""
                    # 生成的视频整体必须与参考视频保持一致，数字人形象也要保持一致，只修改数字人的口播内容与图表内容高亮。
                    # 严格按照 {text} 作为口播内容，不可更改。
                    # """,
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

                    "reference_urls": [reference_video_url]
                },
                "parameters": {
                    "size": "1280*720",
                    "duration": duration,
                    "shot_type": "single",
                    "audio": True,
                    # "watermark": textrue
                }
            }

        async with session.post(VIDEO_API_URL, headers=self.headers, json=payload) as resp:
            data = await resp.json()

            print("\n====== submit_task 返回 ======")
            print(data)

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
                print("任务查询返回：", result)

                status = result["output"]["task_status"]

                print(f"任务{task_id} 状态: {status}")

                if status == "SUCCEEDED":
                    return result["output"]["video_url"]

                if status == "FAILED":
                    # 🔥 打印完整错误
                    print("失败原因：", result)
                    raise Exception(f"视频生成失败: {result}")

            await asyncio.sleep(8)

    async def generate_one(
            self,
            model_name,
            text,
            index,
            image_base64=None,
            reference_video_url=None
    ):

        async with aiohttp.ClientSession() as session:
            task_id = await self.submit_task(
                session=session,
                model_name=model_name,
                text=text,
                image_base64=image_base64,
                reference_video_url=reference_video_url
            )

            video_url = await self.query_task(session, task_id)

            save_path = f"segment-flash3_{index}.mp4"
            r = requests.get(video_url)

            with open(save_path, "wb") as f:
                f.write(r.content)

            print(f"子视频下载完成: {save_path}")

            return save_path, video_url

# =============================
# 主流程
# =============================
async def main_pipeline(image_path):

    # scenes = generate_chart_text(image_path)
    # print(scenes)
    scenes = [
        {
            "scene": 1,
            "text": "大家好，这是一张月度销售额趋势图。横轴为1至12月，纵轴为销售额（单位：百），蓝色折线代表每月实际销售额，整体呈现波动上升态势。"
        },
    ]
    generator = WanVideoGenerator()
    image_base64 = image_to_base64(image_path)

    # ============================
    # 1️⃣ 先生成第一个 I2V 视频
    # ============================

    first_scene = scenes[0]

    first_local_path, first_video_url = await generator.generate_one(
        model_name=MODEL_VIDEO_I2V,
        text=first_scene["text"],
        index=first_scene["scene"],
        image_base64=image_base64
    )

    print("基准视频生成完成：", first_local_path)
    print("基准视频url：", first_video_url)


    # ============================
    # 2️⃣ 用 R2V 生成后续视频
    # ============================

    # tasks = []
    #
    # for scene in scenes[1:]:
    #
    #     tasks.append(
    #         generator.generate_one(
    #             model_name=MODEL_VIDEO_R2V,
    #             text=scene["text"],
    #             index=scene["scene"],
    #             reference_video_url=first_video_url
    #         )
    #     )
    #
    # results = await asyncio.gather(*tasks)
    #
    # all_files = [first_local_path] + [r[0] for r in results]
    #
    # print("\n全部子视频生成完成：")
    # print(all_files)

    # scenes = [
    #     {
    #             "scene": 1*1,
    #             "text": "大家好，我们来看这张月度销售额趋势图。横轴是1到12月，纵轴是销售额数值，单位未标注但范围在0到700之间。蓝色折线代表实际销售额，整体呈现波动走势，没有单调上升或下降趋势。",
    #             "duration_hint": "约10秒"
    #         },
    #     ]

# =============================
# 入口
# =============================

if __name__ == "__main__":

    local_image_path = r"D:\download\e0fa698c3db5455514d2599405fcc57d-1024x640.jpg"

    asyncio.run(main_pipeline(local_image_path))

    # [
    #     {
    #         "scene": 1,
    #         "text": "大家好，这是一张年度销售额折线图。横轴为1至12月，纵轴为销售额（单位：百），蓝色实线代表每月实际销售额，整体呈现波动趋势，最高点出现在3月。"
    #     },
    #     {
    #         "scene": 2,
    #         "text": "图中橙色圆点标注了全年‘最好’月份——3月，销售额达600左右，是全年峰值。该月表现显著优于其他月份，可能受季节性促销或节日拉动影响，值得深入复盘。"
    #     },
    #     {
    #         "scene": 3,
    #         "text": "灰色圆点标出‘最差’月份——10月，销售额约200，为全年最低。对比前后月份，9月与11月均回升至300以上，说明10月存在异常下滑，需排查市场或运营问题。"
    #     },
    #     {
    #         "scene": 4,
    #         "text": "观察整体走势：1–3月快速上升，4月骤降后进入震荡平台期（5–7月），8月小幅反弹，9–10月再次回落，11–12月企稳回升。周期性波动明显，建议结合业务节点分析原因。"
    #     },
    #     {
    #         "scene": 5,
    #         "text": "值得注意的是，11月与12月销售额稳定在450左右，接近年中高点，显示年末旺季效应显现。若能复制3月策略，有望进一步提升峰值表现，实现全年增长目标。"
    #     }
    # ]